"""Measure the memory and time of one build-and-run job for several memory sizes.

Run this first. It shows the real peak memory per job on your machine, which
you then use to choose the cap and the number of jobs in run_stress.py.

    python stress/calibrate.py --sizes 256,512,1024,1536
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from chia.cluster.memory import ProcessTreePeakSampler
from design import build_cmd, run_cmd, write_design

MIB = 2**20


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", default="256,512,1024,1536", help="simulated memory sizes in MiB")
    parser.add_argument("--make-jobs", type=int, default=2)
    args = parser.parse_args()

    print(f"{'mem_MiB':>8} {'build_s':>8} {'build_peak_MiB':>15} {'run_s':>7} {'run_peak_MiB':>13}  check")
    for mem in [int(x) for x in args.sizes.split(",")]:
        workdir = Path(tempfile.mkdtemp(prefix=f"chia_cal_{mem}_"))
        try:
            files = write_design(workdir, mem)

            started = time.monotonic()
            with ProcessTreePeakSampler() as build_sampler:
                build = subprocess.run(build_cmd(workdir, files, make_jobs=args.make_jobs),
                                       capture_output=True, text=True)
            build_s = time.monotonic() - started
            if build.returncode != 0:
                tail = build.stderr.strip().splitlines()[-1:] or ["build failed"]
                print(f"{mem:>8} build failed: {tail[0][:80]}")
                continue

            started = time.monotonic()
            with ProcessTreePeakSampler() as run_sampler:
                run = subprocess.run(run_cmd(workdir), capture_output=True, text=True)
            run_s = time.monotonic() - started
            ok = any(line.startswith("done") for line in run.stdout.splitlines())
            print(f"{mem:>8} {build_s:>8.1f} {build_sampler.peak_rss_bytes / MIB:>15.0f} "
                  f"{run_s:>7.1f} {run_sampler.peak_rss_bytes / MIB:>13.0f}  "
                  f"{'ok' if ok else 'simulation printed no done line'}")
        finally:
            shutil.rmtree(workdir, ignore_errors=True)


if __name__ == "__main__":
    main()
