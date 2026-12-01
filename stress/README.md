# Memory stress test

Synthetic Verilator jobs (build + simulate, with a chosen simulated memory size) run under a
cgroup memory cap, comparing unmanaged execution, fixed concurrency and memory-aware admission.

    python stress/calibrate.py --sizes 512,1000,1500
    systemd-run --user --scope -p MemoryMax=3G -p MemorySwapMax=0 -p OOMPolicy=continue \
        nice -n 10 "$(which python)" stress/run_stress.py --jobs 9 --mem-mib-list 500,1000,1800 \
        --deadline-s 240 --mode admission --warm-peaks 500:520,1000:1005,1800:1815 \
        --safety-factor 1.05 --headroom-mib 128 --seed 11 --label adm_warm

Modes: baseline (all at once), fixed (--workers N), admission. Results: stress/results/.
Caveats: synthetic jobs of about 5 s, one machine (WSL, 8 cores), one cap; warm peaks assume a stable footprint.
