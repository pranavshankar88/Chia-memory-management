"""Run K build-and-simulate jobs together under a memory cap.

Two modes are compared:
  baseline   all jobs start at once, like tasks submitted to Ray with no
             memory information
  admission  a job starts only when its predicted peak fits in the memory
             that is not already reserved (MemoryAdmission + PeakMemoryModel)

Run it inside a cgroup so the cap is real, for example:

  systemd-run --user --scope -p MemoryMax=3G -p MemorySwapMax=0 \\
      -p CPUQuota=400% nice -n 10 \\
      python stress/run_stress.py --mode baseline --jobs 6 --mem-mib 1000
"""
from __future__ import annotations

import argparse
import json
import random
import shlex
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import psutil

from chia.cluster.memory import MemoryAdmission, PeakMemoryModel, ProcessTreePeakSampler
from design import build_cmd, run_cmd, write_design

MIB = 2**20
# Make each job the preferred victim of the kernel OOM killer, so the driver
# itself survives and can report what happened.
OOM_WRAPPER = ["sh", "-c", 'echo 1000 > /proc/self/oom_score_adj 2>/dev/null; exec "$@"', "sh"]


def own_cgroup_dir() -> Path | None:
    try:
        with open("/proc/self/cgroup", encoding="ascii") as handle:
            for line in handle:
                if line.startswith("0::"):
                    return Path("/sys/fs/cgroup") / line.strip()[3:].lstrip("/")
    except OSError:
        pass
    return None


def read_int(path: Path | None) -> int | None:
    if path is None:
        return None
    try:
        text = path.read_text(encoding="ascii").strip()
        return None if text == "max" else int(text)
    except (OSError, ValueError):
        return None


def read_oom_kills(cgroup: Path | None) -> int | None:
    if cgroup is None:
        return None
    try:
        for line in (cgroup / "memory.events").read_text(encoding="ascii").splitlines():
            key, _, value = line.partition(" ")
            if key == "oom_kill":
                return int(value)
    except (OSError, ValueError):
        pass
    return None


def read_psi_full_us(cgroup: Path | None) -> int | None:
    """Total microseconds in which every task of the cgroup was stalled waiting for memory."""
    if cgroup is None:
        return None
    try:
        for line in (cgroup / "memory.pressure").read_text(encoding="ascii").splitlines():
            if line.startswith("full "):
                for field in line.split():
                    if field.startswith("total="):
                        return int(field[len("total="):])
    except (OSError, ValueError):
        pass
    return None


def job_command(index: int, args, base_dir: Path) -> tuple[list[str], Path]:
    workdir = base_dir / f"job{index}"
    if args.job_cmd:
        return shlex.split(args.job_cmd), workdir
    files = write_design(workdir, args.job_sizes[index])
    build = shlex.join(build_cmd(workdir, files, make_jobs=args.make_jobs))
    run = shlex.join(run_cmd(workdir))
    return ["sh", "-c", f"{build} && {run}"], workdir


def run_job(index: int, args, base_dir: Path, t_zero: float) -> dict:
    stop = getattr(args, "deadline_event", None)
    if stop is not None and stop.is_set():
        now = round(time.monotonic() - t_zero, 2)
        return {"job": index, "job_mem_mib": args.job_sizes[index], "ok": False, "killed": False,
                "returncode": -1, "start_s": now, "end_s": now, "seconds": 0.0, "peak_rss_mib": 0.0,
                "tail": "not started: deadline reached"}
    cmd, workdir = job_command(index, args, base_dir)
    started = time.monotonic()
    try:
        proc = subprocess.Popen(
            OOM_WRAPPER + cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
        )
        with ProcessTreePeakSampler(pid=proc.pid, interval_seconds=0.02) as sampler:
            output, _ = proc.communicate()
        returncode = proc.returncode
    except OSError as exc:
        output, returncode, sampler = f"could not start job: {exc}", 127, None
    ended = time.monotonic()
    if not args.keep:
        shutil.rmtree(workdir, ignore_errors=True)
    killed = returncode in (-9, 137) or "Killed" in output
    return {
        "job": index,
        "job_mem_mib": args.job_sizes[index],
        "ok": returncode == 0,
        "killed": killed,
        "returncode": returncode,
        "start_s": round(started - t_zero, 2),
        "end_s": round(ended - t_zero, 2),
        "seconds": round(ended - started, 2),
        "peak_rss_mib": round((sampler.peak_rss_bytes if sampler else 0) / MIB, 1),
        "tail": "" if returncode == 0 else output[-200:],
    }


def max_concurrency(results: list[dict]) -> int:
    events = []
    for r in results:
        events.append((r["start_s"], 1))
        events.append((r["end_s"], -1))
    running = best = 0
    for _, change in sorted(events, key=lambda e: (e[0], e[1])):
        running += change
        best = max(best, running)
    return best


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mode", choices=["baseline", "fixed", "admission"], required=True)
    parser.add_argument("--jobs", type=int, default=6)
    parser.add_argument("--mem-mib", type=int, default=1000, help="simulated memory per job")
    parser.add_argument("--make-jobs", type=int, default=2, help="parallel g++ jobs per build")
    parser.add_argument("--cap-mib", type=int, default=0, help="memory cap; default reads the cgroup's memory.max")
    parser.add_argument("--headroom-mib", type=int, default=256)
    parser.add_argument("--fallback-mib", type=int, default=1024, help="prediction before any job has finished")
    parser.add_argument("--probe", action="store_true", help="admission: run job 0 alone first to learn its peak")
    parser.add_argument("--retries", type=int, default=0,
                        help="baseline: re-run a failed job up to this many times (Ray retries killed tasks)")
    parser.add_argument("--workers", type=int, default=2,
                        help="fixed mode: at most this many jobs at once, with no memory prediction")
    parser.add_argument("--mem-mib-list", default="",
                        help="comma-separated job sizes in MiB, shuffled across the jobs (overrides --mem-mib)")
    parser.add_argument("--seed", type=int, default=1, help="shuffle seed for --mem-mib-list")
    parser.add_argument("--deadline-s", type=float, default=0,
                        help="stop the whole run after this many seconds (0 = no limit); unfinished jobs count as failed")
    parser.add_argument("--safety-factor", type=float, default=1.15,
                        help="admission: multiply the predicted peak by this")
    parser.add_argument("--warm-peaks", default="",
                        help="admission: known peaks as size:peak_MiB pairs, e.g. 500:510,1000:1005 (stands in for profiles of earlier iterations)")
    parser.add_argument("--label", default="", help="free text stored in the result row")
    parser.add_argument("--workdir", default="/tmp/chia_stress")
    parser.add_argument("--out", default="stress_results.jsonl")
    parser.add_argument("--keep", action="store_true", help="keep job directories")
    parser.add_argument("--job-cmd", default="", help="replace the Verilator job with this command (for testing)")
    args = parser.parse_args()
    sizes = [int(x) for x in args.mem_mib_list.split(",")] if args.mem_mib_list else [args.mem_mib]
    args.job_sizes = [sizes[i % len(sizes)] for i in range(args.jobs)]
    random.Random(args.seed).shuffle(args.job_sizes)

    cgroup = own_cgroup_dir()
    cap = args.cap_mib * MIB if args.cap_mib else read_int(cgroup / "memory.max" if cgroup else None)
    if not cap:
        sys.exit("could not read a memory cap from the cgroup; pass --cap-mib or run under systemd-run")

    base_dir = Path(args.workdir).resolve()
    base_dir.mkdir(parents=True, exist_ok=True)
    oom_before = read_oom_kills(cgroup)
    psi_before = read_psi_full_us(cgroup)
    results: list[dict] = []
    lock = threading.Lock()
    model = PeakMemoryModel(safety_factor=args.safety_factor)
    for item in filter(None, args.warm_peaks.split(",")):
        size, _, peak = item.partition(":")
        model.observe(f"mem{int(size)}", int(float(peak) * MIB))
    key = f"mem{args.mem_mib}"
    t_zero = time.monotonic()
    deadline_hit = threading.Event()
    args.deadline_event = deadline_hit

    def on_deadline() -> None:
        deadline_hit.set()
        for child in psutil.Process().children(recursive=True):
            try:
                child.kill()
            except psutil.Error:
                pass

    if args.deadline_s > 0:
        timer = threading.Timer(args.deadline_s, on_deadline)
        timer.daemon = True
        timer.start()

    def own_rss() -> int:
        return psutil.Process().memory_info().rss

    def record(result: dict) -> None:
        with lock:
            results.append(result)
            if result["ok"] and result["peak_rss_mib"] > 0:
                model.observe(f"mem{result['job_mem_mib']}", int(result["peak_rss_mib"] * MIB))

    if args.mode in ("baseline", "fixed"):
        def worker(i: int) -> None:
            attempts = 0
            killed_attempts = 0
            wasted = 0.0
            first_start = None
            while True:
                attempts += 1
                with slots:
                    result = run_job(i, args, base_dir, t_zero)
                if first_start is None:
                    first_start = result["start_s"]
                killed_attempts += int(result["killed"])
                if not result["ok"]:
                    wasted += result["seconds"]
                if result["ok"] or attempts > args.retries or deadline_hit.is_set():
                    break
            result.update(start_s=first_start, seconds=round(result["end_s"] - first_start, 2),
                          attempts=attempts, killed_attempts=killed_attempts, wasted_s=round(wasted, 2))
            record(result)

        slots = threading.Semaphore(args.workers if args.mode == "fixed" else args.jobs)
        threads = [threading.Thread(target=worker, args=(i,)) for i in range(args.jobs)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    else:
        headroom = args.headroom_mib * MIB
        gate = MemoryAdmission(lambda: cap - own_rss(), headroom_bytes=headroom, poll_seconds=0.2)

        def predicted(index: int) -> int:
            with lock:
                value = model.predict(f"mem{args.job_sizes[index]}", fallback_bytes=0)
            if value == 0:
                value = int(args.fallback_mib * MIB * model.safety_factor)
            # a single job must always be able to run alone
            return min(value, cap - own_rss() - headroom - 128 * MIB)

        first = 0
        if args.probe:
            result = run_job(0, args, base_dir, t_zero)
            result.update(predicted_mib=None, admission_wait_s=0.0)
            record(result)
            first = 1

        workers: list[threading.Thread] = []
        for i in range(first, args.jobs):
            if deadline_hit.is_set():
                break
            pred = predicted(i)
            reservation = gate.reservation(pred)
            waited_from = time.monotonic()
            reservation.__enter__()  # blocks until the predicted peak fits
            waited = time.monotonic() - waited_from

            def work(i=i, reservation=reservation, pred=pred, waited=waited) -> None:
                try:
                    result = run_job(i, args, base_dir, t_zero)
                    result.update(predicted_mib=round(pred / MIB, 1), admission_wait_s=round(waited, 2))
                    record(result)
                finally:
                    reservation.__exit__(None, None, None)

            thread = threading.Thread(target=work)
            thread.start()
            workers.append(thread)
        for t in workers:
            t.join()

    wall = time.monotonic() - t_zero
    oom_after = read_oom_kills(cgroup)
    psi_after = read_psi_full_us(cgroup)
    results.sort(key=lambda r: r["job"])
    summary = {
        "mode": args.mode,
        "label": args.label,
        "workers": args.workers if args.mode == "fixed" else None,
        "jobs": args.jobs,
        "mem_mib": args.mem_mib,
        "mem_mib_list": args.mem_mib_list,
        "cap_mib": round(cap / MIB),
        "completed": sum(r["ok"] for r in results),
        "failed": sum(not r["ok"] for r in results),
        "killed": sum(r.get("killed_attempts", int(r["killed"])) for r in results),
        "attempts": sum(r.get("attempts", 1) for r in results),
        "wasted_s": round(sum(r.get("wasted_s", 0) for r in results), 1),
        "retries_allowed": args.retries,
        "cgroup_oom_kill_events": None if None in (oom_before, oom_after) else oom_after - oom_before,
        "timed_out": deadline_hit.is_set(),
        "memory_stall_s": None if None in (psi_before, psi_after) else round((psi_after - psi_before) / 1e6, 1),
        "wall_s": round(wall, 1),
        "max_concurrent_jobs": max_concurrency(results),
        "cgroup_peak_mib": None if cgroup is None else (
            None if read_int(cgroup / "memory.peak") is None else round(read_int(cgroup / "memory.peak") / MIB)),
        "results": results,
    }
    print(json.dumps({k: v for k, v in summary.items() if k != "results"}, indent=2))
    for r in results:
        print(f"  job {r['job']}: ok={r['ok']} killed={r['killed']} start={r['start_s']}s end={r['end_s']}s "
              f"peak={r['peak_rss_mib']}MiB predicted={r.get('predicted_mib')}")
    with open(args.out, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(summary) + "\n")


if __name__ == "__main__":
    main()
