#!/usr/bin/env python3
"""Mixed Verilator workload dispatched as real @ChiaFunction calls on Ray.

Arms (--ledger):
  off   Ray default scheduling, the jobs request no memory.
  cold  memory ledger on, no prior knowledge. Use --probe so it has history.
  warm  memory ledger on, seeded with --warm-peaks "500:560,1000:1100,1800:1900".

A failed attempt (non-zero exit, e.g. the cgroup OOM killer took g++) raises in
the worker, so its partial peak is NOT recorded. The driver retries it, up to
--retries times, and counts it as a kill.
"""
import argparse, collections, json, os, random, shutil, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
MIB = 1 << 20


# ---- cgroup helpers (the cgroup this process lives in) ----------------------
def _cg():
    try:
        for line in open("/proc/self/cgroup"):
            if line.startswith("0::"):
                return "/sys/fs/cgroup" + line.strip()[3:]
    except OSError:
        pass
    return None


def _read(name):
    d = _cg()
    try:
        return open(f"{d}/{name}").read()
    except Exception:
        return ""


def cg_cap_mib():
    v = _read("memory.max").strip()
    return int(v) // MIB if v.isdigit() else None


def cg_events():
    return {k: int(v) for k, v in (l.split() for l in _read("memory.events").splitlines() if l.strip())}


def cg_full_stall_us():
    for l in _read("memory.pressure").splitlines():
        if l.startswith("full"):
            return int(dict(p.split("=") for p in l.split()[1:])["total"])
    return 0


class AnonSampler:
    """Peak/mean anonymous memory of this cgroup (excludes reclaimable page cache)."""
    def __init__(self, interval=0.2):
        import threading
        self.interval, self.peak, self.total, self.n = interval, 0, 0, 0
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)

    def _anon(self):
        for line in _read("memory.stat").splitlines():
            if line.startswith("anon "):
                return int(line.split()[1])
        return 0

    def _run(self):
        while not self._stop.is_set():
            a = self._anon()
            self.peak = max(self.peak, a); self.total += a; self.n += 1
            self._stop.wait(self.interval)

    def start(self):
        self._t.start()

    def stop(self):
        self._stop.set(); self._t.join()
        return round(self.peak / MIB), round(self.total / max(self.n, 1) / MIB)


# ---- the job (runs inside the Ray worker) -----------------------------------
def _run_job(mem_mib, make_jobs, repeat=1):
    import subprocess
    from pathlib import Path
    sys.path.insert(0, HERE)
    import design
    try:   # make this job (and its children) the OOM killer's first choice, not raylet/driver
        open("/proc/self/oom_score_adj", "w").write("1000")
    except OSError:
        pass
    t0 = time.time()
    rc, step = 0, "build"
    for _rep in range(repeat):      # K build+run cycles: a late kill loses all earlier cycles
        wd = Path(tempfile.mkdtemp(prefix="rstress_"))   # design.py wants a Path
        try:
            files = design.write_design(wd, mem_mib)
            if not files:
                files = sorted(f for f in os.listdir(wd) if f.endswith((".v", ".sv")))
            for step, cmd in (("build", design.build_cmd(wd, files, make_jobs=make_jobs)),
                              ("run", design.run_cmd(wd))):
                rc = subprocess.run(cmd, cwd=wd, shell=isinstance(cmd, str),
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
                if rc != 0:
                    break
        finally:
            shutil.rmtree(wd, ignore_errors=True)
        if rc != 0:
            break
    info = {"t0": t0, "t1": time.time(), "rc": rc, "step": step, "mem_mib": mem_mib}
    if rc != 0:
        raise RuntimeError("JOBFAIL " + json.dumps(info))
    return info


def make_job(size):
    from chia.base.ChiaFunction import ChiaFunction

    def job(mem_mib, make_jobs, repeat=1):
        return _run_job(mem_mib, make_jobs, repeat)
    job.__name__ = job.__qualname__ = f"vjob_{size}"     # ledger key = size class
    return ChiaFunction(num_cpus=1, max_retries=0)(job)


def parse_fail(exc):
    cause = getattr(exc, "cause", None) or exc
    s = str(cause)
    if "JOBFAIL " in s:
        try:
            return json.loads(s.split("JOBFAIL ", 1)[1].strip().splitlines()[0])
        except Exception:
            pass
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ledger", choices=["off", "cold", "warm"], default="off")
    ap.add_argument("--jobs", type=int, default=9)
    ap.add_argument("--mem-mib-list", default="500,1000,1800")
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--make-jobs", type=int, default=2)
    ap.add_argument("--repeat", type=int, default=1, help="build+run cycles per job (longer jobs)")
    ap.add_argument("--cpus", type=int, default=8)
    ap.add_argument("--ray-memory-mib", type=int, default=0, help="0 = cgroup cap - 800")
    ap.add_argument("--headroom-mib", type=int, default=256)
    ap.add_argument("--safety-factor", type=float, default=1.15)
    ap.add_argument("--warm-peaks", default="")
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--probe-parallel", action="store_true")
    ap.add_argument("--retries", type=int, default=3)
    ap.add_argument("--deadline-s", type=float, default=300)
    ap.add_argument("--ray-oom-monitor", choices=["on", "off"], default="on")
    ap.add_argument("--label", default="")
    ap.add_argument("--out", default="")
    a = ap.parse_args()

    if a.ray_oom_monitor == "off":
        os.environ["RAY_memory_monitor_refresh_ms"] = "0"
    import psutil, ray
    cap = cg_cap_mib()
    ray_mem = a.ray_memory_mib or ((cap - 800) if cap else 4096)
    ray.init(num_cpus=a.cpus, _memory=ray_mem * MIB, object_store_memory=128 * MIB,
             include_dashboard=False, logging_level="ERROR")
    from chia.base.ChiaFunction import get   # unwraps the profiler's _ProfiledResult
    from chia.trace.profiler import start_collector
    start_collector()
    ray_overhead = sum(p.memory_info().rss for p in [psutil.Process()] +
                       psutil.Process().children(recursive=True)) // MIB

    sizes = [int(x) for x in a.mem_mib_list.split(",")]
    jobs = [sizes[i % len(sizes)] for i in range(a.jobs)]
    random.Random(a.seed).shuffle(jobs)
    JOB = {s: make_job(s) for s in sorted(set(jobs))}

    ledger = None
    if a.ledger != "off":
        from chia.cluster.memory_ledger import enable_memory_awareness
        warm = {}
        if a.ledger == "warm":
            for part in a.warm_peaks.split(","):
                s, _, p = part.partition(":")
                warm[f"vjob_{int(s)}"] = int(float(p) * MIB)
            assert warm, "--ledger warm needs --warm-peaks"
        ledger = enable_memory_awareness(safety_factor=a.safety_factor,
                                         headroom_mib=a.headroom_mib, warm_peaks=warm)

    ev0, stall0 = cg_events(), cg_full_stall_us()
    anon = AnonSampler()
    anon.start()
    stats = dict(attempts=0, kills=0, wasted_s=0.0, completed=0, failed=0)
    errs, spans = collections.Counter(), []
    first_err = []
    pending, tries = {}, collections.Counter()
    T0 = time.time()
    deadline = T0 + a.deadline_s
    timed_out = False

    def submit(idx):
        tries[idx] += 1
        stats["attempts"] += 1
        pending[JOB[jobs[idx]].chia_remote(jobs[idx], a.make_jobs, a.repeat)] = idx

    def settle(ref):
        idx = pending.pop(ref)
        try:
            info = get(ref)
            spans.append((info["t0"], info["t1"]))
            stats["completed"] += 1
            return True
        except Exception as e:
            f = parse_fail(e)
            if not first_err:
                first_err.append(str(e)[-1800:])
            errs[type(getattr(e, "cause", None) or e).__name__] += 1
            stats["kills"] += 1
            if f:
                spans.append((f["t0"], f["t1"]))
                stats["wasted_s"] += f["t1"] - f["t0"]
            if tries[idx] <= a.retries:
                submit(idx)
            else:
                stats["failed"] += 1
            return False

    todo = list(range(len(jobs)))
    probe_s = 0.0
    if a.probe:   # one job per size class, serially, so the ledger has history
        for s in sorted(set(jobs)):
            idx = next(i for i in todo if jobs[i] == s)
            todo.remove(idx)
            submit(idx)
            if not a.probe_parallel:
                while pending and time.time() < deadline:
                    done, _ = ray.wait(list(pending), num_returns=1, timeout=1.0)
                    for r in done:
                        settle(r)
        while pending and time.time() < deadline:
            done, _ = ray.wait(list(pending), num_returns=1, timeout=1.0)
            for r in done:
                settle(r)
        probe_s = time.time() - T0
    for idx in todo:
        submit(idx)
    while pending:
        if time.time() > deadline:
            timed_out = True
            for r in list(pending):
                ray.cancel(r, force=True)
            break
        done, _ = ray.wait(list(pending), num_returns=1, timeout=1.0)
        for r in done:
            settle(r)
    wall = (time.time() - T0) if not timed_out else a.deadline_s

    ev1 = cg_events()
    anon_peak, anon_mean = anon.stop()
    ev = [(t, +1) for t0, t1 in spans for t in (t0,)] + [(t1, -1) for t0, t1 in spans]
    cur = mx = 0
    for _, d in sorted(ev):
        cur += d; mx = max(mx, cur)
    ledger_stats = ray.get(ledger.stats.remote()) if ledger is not None else None
    out = dict(probe_s=round(probe_s, 1), label=a.label or a.ledger, ledger=a.ledger, probe=a.probe, seed=a.seed, repeat=a.repeat,
               jobs=a.jobs, sizes=jobs, cap_mib=cap, ray_memory_mib=ray_mem,
               ray_overhead_mib=ray_overhead, ray_oom_monitor=a.ray_oom_monitor,
               completed=stats["completed"], failed=stats["failed"], attempts=stats["attempts"],
               kills=stats["kills"], wasted_s=round(stats["wasted_s"], 1), timed_out=timed_out,
               wall_s=round(wall, 1), max_concurrent=mx, error_types=dict(errs),
               cgroup_oom_kill_events=ev1.get("oom_kill", 0) - ev0.get("oom_kill", 0),
               memory_stall_s=round((cg_full_stall_us() - stall0) / 1e6, 1),
               anon_peak_mib=anon_peak, anon_mean_mib=anon_mean,
               ledger_stats=ledger_stats, first_error=(first_err[0] if first_err else None))
    print(json.dumps(out))
    if a.out:
        open(a.out, "a").write(json.dumps(out) + "\n")
    ray.shutdown()


if __name__ == "__main__":
    main()
