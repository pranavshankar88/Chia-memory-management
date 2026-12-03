# Memory-aware CHIA execution: results and trade-off analysis

Question: when several tool jobs (Verilator builds and simulations) share one
node under a hard memory cap, what does it cost to run them without memory
awareness, and what does a measured-peak ledger buy us, in kills, memory and
latency?

All numbers below come from the raw files in `stress/results/`. Every table is
mean over seeds 11 to 18 unless stated otherwise.

## 1. What was built

- **Peak measurement.** `ProcessTreePeakSampler` (in `chia/cluster/memory.py`)
  samples the RSS of the worker's whole process tree. The CHIA profiler hook
  records it for every profiled call.
- **Memory ledger** (`chia/cluster/memory_ledger.py`). A Ray actor keeps a
  `PeakMemoryModel` per function. At dispatch it adds
  `memory = 1.15 * max(EWMA, running max) + headroom` to the Ray options,
  clamped to the largest node, so Ray's own scheduler queues tasks that do not
  fit. It is applied on both `fn.chia_remote(...)` and
  `fn.options(...).chia_remote(...)`. It does nothing until enabled.
- **Stress harness.** `stress/run_stress.py` (standalone, no Ray) and
  `stress/ray_stress.py` (real `@ChiaFunction` calls on Ray). Workload: 9
  Verilator build-and-run jobs with memory arrays of 500, 1000 and 1800 MiB,
  under a systemd scope with `MemoryMax=3G`, no swap. A failed attempt is
  retried up to 3 times and counted as a kill. Ray's memory budget is set to
  the cap minus 800 MiB for Ray's own processes.

There are no LLM agents in these experiments. The jobs stand in for the tool
calls a CHIA loop makes.

## 2. Standalone harness (no Ray), 8 seeds

Raw data: `stress/results/mixed_eval_seeds11-18.jsonl` (40 runs, 9 jobs each).

| Policy (label) | Runs with kills | Mean kills | Wall, s (sd) | Max concurrency | Mean peak cgroup MiB | Mean wasted s |
|---|---|---|---|---|---|---|
| No control (baseline) | 8 of 8 | 4.6 | 37.6 (4.2) | 9 | 3072 | 91.0 |
| Fixed concurrency 2 | 2 of 8 | 0.2 | 30.1 (2.5) | 2 | 2642 | 1.7 |
| Fixed concurrency 3 | 4 of 8 | 0.9 | 28.3 (4.3) | 3 | 2794 | 8.4 |
| Admission, default settings (adm_default) | 0 of 8 | 0.0 | 36.9 (1.5) | 3 | 1832 | 0.0 |
| Admission, warm-started, tighter margin (adm_warm) | 0 of 8 | 0.0 | 32.2 (1.1) | 4 | 1921 | 0.0 |

Peak cgroup memory is the kernel's `memory.peak` for the run, which includes
page cache, so it is an upper bound on memory in use and the baseline sits at
the 3072 MiB cap. Baseline, fixed 2 and fixed 3 were allowed 3 retries per
job. Both admission runs were allowed none and still finished every job.

All jobs finished in every run and no run hit the deadline. In this 9-job
setting the baseline did not stall: it finished every run, paying about 4.6
kills per run in retries. A stall with no kills at all (memory pressure stall
near 94% for tens of minutes) was seen in an earlier, larger sweep that is not
part of this data. Both admission variants were kill-free in all 8 runs.

The two admission runs differ in more than one way. adm_warm was seeded with
known peaks (`--warm-peaks 500:520,1000:1005,1800:1815`) and used a tighter
margin (`--safety-factor 1.05 --headroom-mib 128`). adm_default's command was
not recorded in the README; the label suggests the harness defaults at the
time (safety factor 1.15, headroom 256 MiB, a 1024 MiB reservation for
unknown peaks). adm_warm was about 13% faster (36.9 s to 32.2 s) and within
about 7% of fixed 2 and 14% of fixed 3, but these data cannot say how much of
the gain is the warm start and how much is the tighter margin.

Admission also had the lowest peak cgroup memory, 1832 to 1921 MiB against
2642 for fixed 2 (27 to 31% lower), 2794 for fixed 3 and 3072 for the
baseline, which is pinned at the cap. Its maximum concurrency was similar to
fixed 2, so a likely reason is that it avoids running the largest jobs
together. That explanation was not checked. The peak includes page cache, so
treat these as upper bounds.

## 3. Real ChiaFunction calls on Ray, 8 seeds

| Arm | Kill-free runs | Mean kills | Wall, s (sd) | Peak anon MiB | Mean anon MiB |
|---|---|---|---|---|---|
| Ray default | 0 of 8 | 18.5 | 68.1 (12.9) | 3039 | 2413 |
| Fixed 2 CPUs | 7 of 8 | 0.1 | 32.9 (5.0) | 2630 | 1122 |
| Fixed 3 CPUs | 2 of 8 | 1.2 | 31.7 (7.5) | 2895 | 1412 |
| Ledger, margin 1.15 / 256 MiB | 8 of 8 | 0.0 | 44.5 (9.2) | 2456 | 1055 |
| Ledger, margin 1.05 / 128 MiB | 8 of 8 | 0.0 | 40.7 (8.1) | 2450 | 1145 |
| Ledger, margin 1.0 / 0 MiB | 8 of 8 | 0.0 | 37.3 (7.0) | 2430 | 1187 |

The cap is 3072 MiB. Every arm except Ray default finished all 9 jobs in every
run. Ray default never finished all 9 in any run. In the seed 11 runs, Ray's own
OOM monitor never acted: with it on or off, every failure was a kernel cgroup
kill (the error types were all job failures and the kill counts matched the
cgroup oom_kill events).

The same workload is much harsher here than in section 2: Ray default averaged
18.5 kills and never finished all 9 jobs, against 4.6 kills and every run
complete without Ray. Ray's own processes use part of the 3 GB cap, which is
a likely cause, but this has not been isolated.

## 4. Findings

1. **Unmodified CHIA on Ray fails under a node memory cap.** It runs up to 8
   jobs at once, averages 18.5 kills per run and sits at 3039 MiB against the
   3072 MiB cap.
2. **Most of the fix is limiting concurrency.** Fixed 2 CPUs is the fastest
   safe setting here. The right number depends on the job mix: 3 CPUs was
   kill-free in only 2 of 8 runs.
3. **The ledger removes the remaining kills without anyone choosing a
   concurrency.** 0 kills in all 24 ledger runs of the margin sweep, 19 to 20%
   lower peak anonymous memory than the default arm and 7 to 8% lower than
   fixed 2.
4. **The price is latency, and part of it is safety margin.** Wall time was
   44.5 s at the default margin and 37.3 s at 1.0 / 0, against 32.9 s for fixed
   2. Only the default-margin gap to fixed 2 (about 12 s) is clearly outside
   the run-to-run noise. The differences between the three margins, and between
   the tightest margin and fixed 2, are about 2 sigma or less and should not be
   read as established.
5. **Cold start works with a probe.** One serial job per size class gave the
   ledger its history, and cold matched warm in an earlier run (42.3 s against
   41.8 s, 0 kills in 8 of 8). Without a probe all jobs are submitted before
   any peak is known and nothing is constrained.

## 5. Robustness to wrong warm-start peaks (earlier session, 8 seeds)

Seeds were scaled from the measured peaks. Because the reservation also adds
15% and 256 MiB, the effective reservation relative to the true peak is:

| Seed scale | 500 class | 1000 class | 1800 class | Kill-free | Mean kills | Wall, s | Max concurrency |
|---|---|---|---|---|---|---|---|
| 30% | 80% | 58% | 48% | 0 of 8 | 1.6 | 32.2 | 4 |
| 50% | 103% | 81% | 71% | 5 of 8 | 0.4 | 31.3 | 3 |
| 70% | 126% | 104% | 94% | 8 of 8 | 0.0 | 33.7 | 3 |
| 130% | n/a | n/a | n/a | 8 of 8 | 0.0 | 40.4 | 2 |

All jobs finished in every run. Even at 30% seeds the ledger averaged 1.6 kills
per run, against 18.5 unmanaged. The 70% arm was a mild test, since only the
largest class was under-reserved, and by about 6%. These wall times come from a
different session than section 3 and are not directly comparable (the same
default-margin ledger arm moved from 41.8 s to 44.5 s between sessions).

## 6. Known weaknesses

- **Estimates never go down.** `PeakMemoryModel.predict` uses the larger of the
  EWMA and the running maximum, and the maximum is never reduced. Seeds 30%
  too high stayed exactly at 1.15 times the seed. One spike, or one bad warm
  start, inflates reservations for the rest of the run. A maximum over the
  last N observations would fix this.
- **Reservations are fixed at submit time.** Within a batch submitted together
  the ledger cannot correct itself. Only retried jobs get a fresh prediction.
  Asking the ledger when a task starts, not when it is submitted, would fix it.
- **Failed attempts are not recorded**, so the ledger learns only from
  successes.
- **The key is the function name.** A function whose footprint varies with its
  input needs a finer key.
- **Peak anonymous memory is sampled every 0.2 s**, so it is a lower bound,
  and it includes Ray's own processes.

## 7. Limitations

One machine, one cap (3 GB), 9 synthetic jobs in 3 sizes, jobs of roughly 5 to
15 seconds so a kill is cheap (section 8 repeats each job 4 or 8 times to test longer ones), accurate warm peaks from a single calibration
run, and no LLM calls. The result does not yet show how the ledger behaves in a
full agentic loop. `examples/riscv_extensions/multi_loop.py` fans out up to 4
pipelines at once and is the natural next target, but it needs Chipyard.

## 8. Longer jobs: when does the ledger win on time?

Setup. Same 9-job mixes (three jobs each of the 500, 1000 and 1800 MiB classes), 3 GB cgroup cap, 8 seeds. Each job repeats its build+run cycle K times (--repeat K), so a kill late in a job loses all earlier cycles. A watchdog outside the driver (systemd RuntimeMaxSec) kills any run that writes no result and records it as stalled; stalled runs are left out of the means and of the paired comparison. The ledger arm starts warm (568/1087/1872 MiB) with safety factor 1.0 and headroom 0. Raw data: stress/results/ray_long_rep4_seeds11-18.jsonl and ray_long_rep8_seeds11-18.jsonl. Scripts: stress/long_sweep.sh and stress/agg_long.py.

REP=4 (about 160 to 200 s per run), 8 seeds, no stalls:

  arm               complete   kill-free   kills/run   wasted s/run   wall s   peak anon MiB
  cpus2             8/8        1/8         1.0         30.6           164.5    2930
  cpus3             4/8        0/8         4.6         102.2          153.3    3029
  ledger 1.15/256   8/8        8/8         0.0         0.0            204.3    2512
  ledger 1.0/0      8/8        8/8         0.0         0.0            185.1    2515

The cpus3 wall time is not comparable: half its runs did not finish all 9 jobs. Paired by seed against cpus2, the ledger costs +39.8 +/- 15.7 s (default margin, about 2.5 standard errors) and +20.7 +/- 15.0 s (tight margin, within noise).

REP=8 (about 280 s per run), 8 seeds, two arms:

  arm            stalled   complete   kill-free   kills/run   wasted s/run   wall s (sd)   peak anon MiB
  cpus2          1/8       7/7        0/7         2.0         76.1           278.8 (24.8)  3032
  ledger 1.0/0   0/8       8/8        7/8         0.1         3.8            285.7 (7.0)   2524

Paired by seed over the 7 seeds where both arms finished: ledger wall time +4.8 +/- 10.0 s (no measurable difference), wasted work saved 71.8 s per run.

What this shows.
- Time: fixed 2 CPUs is faster at REP=4. At REP=8 the two are indistinguishable. Wasted work per kill under fixed 2 CPUs is about 31 s at REP=4 and about 38 s at REP=8. On this workload, wall-time break-even lies between these two job lengths. Two job lengths are not enough to give a curve.
- Safety and predictability: the ledger arms had no stalls, and one kill in the 8 ledger runs at REP=8 and none in the 16 at REP=4. Fixed 2 CPUs peaked at 3032 MiB against a 3072 MiB cap, versus 2524 MiB for the ledger. Wall-time spread across seeds at REP=8 was 7 s for the ledger and 25 s for fixed 2 CPUs.
- Stalls: cpus2 seed 11 stalled at REP=6 (the calibration run, stopped by hand after about 85 minutes: cgroup at its limit, no OOM kill, memory pressure about 98%) and again at REP=8 (stopped by the watchdog). It did not stall at REP=4. Both are the same seed, so this is one reproducible job ordering, not two independent events and not a rate.

Caveats.
- The paired wall comparison is conservative toward fixed 2 CPUs: its stalled run is excluded, and a stalled run is far slower than any completed one.
- The ledger arm was warm-started with accurate peaks, which is its best case. Cold start and wrong peaks are covered in sections 3 and 5.
- The tight margin leaves no slack, and one REP=8 ledger run did lose one attempt. Zero kills is not claimed for it.
- Fixed 3 CPUs and the default-margin ledger were not run at REP=8. The two-arm REP=8 sweep was made from stress/long_sweep.sh by deleting the cpus3 and ledger_1.15_256 lines.
- The cause of the ledger's REP=4 time penalty is not explained. One guess, that reservations for 1800 MiB jobs are clamped to the whole node, is not supported: the tight-margin arm ran 3 jobs at once.
- One synthetic workload, 3 GB cap, 8 seeds, so wall-time differences under about 20 s should not be treated as established.

Bottom line. The ledger's value on this workload is safety and predictability. On time it is behind for short jobs and about level at REP=8.

## 9. Reproduce

```
export PYTHONPATH=$PWD
BASE="systemd-run --user --scope -q -p MemoryMax=3G -p MemorySwapMax=0 -p OOMPolicy=continue nice -n 10 $(which python) stress/ray_stress.py --deadline-s 240 --out out.jsonl"
$BASE --seed 11 --ledger off --label default
$BASE --seed 11 --ledger off --cpus 2 --label cpus2
$BASE --seed 11 --ledger warm --warm-peaks "500:568,1000:1087,1800:1872" --label ledger
```

Raw data: `stress/results/ray_final_seeds11-18.jsonl`,
`stress/results/ray_wrong_peaks_seeds11-18.jsonl`,
`stress/results/mixed_eval_seeds11-18.jsonl`.

Longer jobs (section 8). These need systemd user scopes: the script enforces a hard per-run watchdog with RuntimeMaxSec, and records a run with no result as stalled.

```
REP=4 bash stress/long_sweep.sh                       # 4 arms x 8 seeds, about 1.5 hours
python stress/agg_long.py stress_ray_long.jsonl

sed -e '/run_arm \$s cpus3/d' -e '/run_arm \$s ledger_1.15_256/d' stress/long_sweep.sh > /tmp/long_sweep2.sh
REP=8 WD=1200 OUT=stress_ray_long8.jsonl PROGRESS=stress_ray_long8.progress bash /tmp/long_sweep2.sh   # 2 arms, about 2 hours
python stress/agg_long.py stress_ray_long8.jsonl
```

Raw data: stress/results/ray_long_rep4_seeds11-18.jsonl, stress/results/ray_long_rep8_seeds11-18.jsonl, the two .progress files beside them, and stress/results/STALL_cpus2_repeat6.txt (the REP=6 stall).

## 10. Memory-cap sweep: does the ledger adapt without tuning?

Question. The best fixed concurrency depends on the memory budget. Does the ledger find a good setting at each cap without anyone choosing it? Pass criterion, set before the run: the ledger is kill-free in every run and within about 10% of the best kill-free fixed setting on wall time, at each cap.

Setup. The same 9-job mix as sections 2 and 3, one build+run per job. Caps of 4, 5 and 6 GB (cgroup MemoryMax, no swap, Ray memory budget = cap minus 800 MiB), 8 seeds per cap, 6 arms per seed: fixed 2, 3, 4 and 6 CPUs, and the ledger (warm peaks 568/1087/1872 MiB) with margin 1.15/256 and 1.0/0. A 360 s watchdog outside the driver; no run stalled (144 runs). Raw data: stress/results/ray_caps_4_5_6G_seeds11-18.jsonl. Scripts: stress/cap_sweep.sh and stress/agg_caps.py.

Columns: runs with no kills (of 8), mean kills per run, mean wasted work s per run, wall s (sd), mean max concurrency, mean peak anonymous MiB.

  4 GB cap
  arm              kill-free  kills  wasted  wall (sd)    conc  anon
  fixed 2 CPUs     8/8        0.0    0.0     37.8 (5.7)   2.0   2808
  fixed 3 CPUs     7/8        0.2    2.5     35.0 (5.4)   3.0   3376
  fixed 4 CPUs     3/8        0.9    12.7    35.1 (5.7)   4.0   3783
  fixed 6 CPUs     1/8        1.2    25.9    38.4 (6.7)   6.0   3986
  ledger 1.15/256  7/8        0.1    1.2     43.2 (1.3)   2.5   2463
  ledger 1.0/0     8/8        0.0    0.0     36.7 (2.7)   3.4   2661

  5 GB cap
  arm              kill-free  kills  wasted  wall (sd)    conc  anon
  fixed 2 CPUs     8/8        0.0    0.0     36.9 (3.8)   2.0   2865
  fixed 3 CPUs     8/8        0.0    0.0     30.6 (2.8)   3.0   3517
  fixed 4 CPUs     6/8        0.2    3.2     31.5 (2.0)   4.0   4401
  fixed 6 CPUs     7/8        0.1    2.8     29.6 (2.5)   6.0   4278
  ledger 1.15/256  8/8        0.0    0.0     35.6 (1.9)   3.4   2781
  ledger 1.0/0     8/8        0.0    0.0     31.9 (3.0)   4.4   3351

  6 GB cap
  arm              kill-free  kills  wasted  wall (sd)    conc  anon
  fixed 2 CPUs     8/8        0.0    0.0     37.2 (3.0)   2.0   2640
  fixed 3 CPUs     8/8        0.0    0.0     29.6 (1.5)   3.0   3410
  fixed 4 CPUs     8/8        0.0    0.0     30.4 (3.8)   4.0   4033
  fixed 6 CPUs     8/8        0.0    0.0     30.9 (3.7)   6.0   4207
  ledger 1.15/256  8/8        0.0    0.0     32.7 (3.6)   3.8   3566
  ledger 1.0/0     8/8        0.0    0.0     32.1 (2.9)   4.9   3698

What this shows.
- The best kill-free fixed setting changes with the cap: 2 CPUs at 4 GB, 3 CPUs at 5 and 6 GB. Settings above it paid kills at the smaller caps. At 4 GB, 4 and 6 CPUs were kill-free in only 3 and 1 of 8 runs, and 6 CPUs wasted 25.9 s of work per run on average. At 6 GB every fixed setting was kill-free.
- Ledger 1.0/0 was kill-free in all 24 runs. Wall time against the best kill-free fixed setting, paired by seed: -1.1 +/- 2.1 s at 4 GB, +1.2 +/- 1.6 s at 5 GB, +2.5 +/- 1.1 s at 6 GB (ratios 0.97, 1.04, 1.09). Its mean maximum concurrency grew with the cap (3.4, 4.4, 4.9). The pass criterion is met, narrowly at 6 GB, where it is about 9% slower than fixed 3 CPUs and the gap is about two standard errors.
- Ledger 1.15/256 fails the 10% criterion at every cap (ratios 1.14, 1.16, 1.11) and had one run with kills at 4 GB (7 of 8 kill-free). With accurate peaks the default margin costs 11 to 16% on time. The single kill was not investigated.
- Peak anonymous memory for ledger 1.0/0 was 2661, 3351 and 3698 MiB, against 3986, 4278 and 4207 MiB for fixed 6 CPUs.

Caveats.
- The best kill-free fixed setting was chosen after seeing these runs. That favors the fixed baseline, because a user would not know it in advance. At 4 GB fixed 3 CPUs was kill-free in 7 of 8 runs, so the choice of 2 CPUs there rests on one run.
- The ledger arms had warm, accurate peaks. Jobs are short (runs of 30 to 45 s), so a kill costs little. 8 seeds, one synthetic workload.
- At 6 GB every fixed setting is safe, so the ledger only costs time there.
- The supported claim is that the ledger needs no hand-tuned concurrency across memory budgets. It does not show the ledger is faster.

## 11. KV-cache profile (vLLM on a GB10)

Question. How much KV cache do concurrent requests hold, and what does prefix reuse save?

Setup. vLLM 0.11.0 on an NVIDIA GB10, model Qwen2.5-0.5B-Instruct, --gpu-memory-utilization 0.1, --max-model-len 16384, eager mode (--enforce-eager). torch.compile fails at startup on this machine, because a Triton check rejects CUDA 13.0, so the server ran uncompiled and absolute latencies are slower than a tuned server. The shared environment had transformers 5.23, which this vLLM could not use, so an older transformers (4.57.6, with tokenizers 0.22.2 and huggingface-hub 0.36.2) was installed in a separate folder used only for this server. KV capacity was 752,576 tokens with prefix caching off and 756,480 with it on, about 8.6 GiB at 12 KiB per token (24 layers, 2 KV heads, head dim 64, 16-bit; computed from the model config, not measured). Metrics were polled every 50 ms while requests ran. Each batch: N concurrent requests with distinct (salted) prompts, 128 generated tokens each, 2 repetitions. Script: stress/kv_profile.py. Raw data and logs: stress/results/kv_gb10_prefix_off.json, kv_gb10_prefix_on.json, kv_off.log, kv_on.log.

Peak KV usage (% of capacity) / mean latency (ms), prefix caching off, first repetition:

  prompt tokens   1 request      8 requests     32 requests    64 requests
  494             0.08 / 911     0.66 / 1005    2.65 / 1615    5.26 / 2472
  1798            0.26 / 944     2.05 / 1306    8.12 / 2619    16.19 / 4682
  5278            0.72 / 1051    5.74 / 2022    22.84 / 6528   35.25 / 16059

Prefix reuse: a 2,642-token shared prefix, requests one after another, 16 generated tokens (latency in ms):

  request          0      1      2      3       4      5
  caching off      82.6   76.6   75.9   112.4   76.3   76.5
  caching on       82.9   33.1   34.9   71.8    30.3   29.5

With caching on, request 0 reused 0 of 2,642 tokens and requests 1 to 5 each reused 2,624 (99.3%).

What this shows.
- Peak KV usage is the number of tokens held: (prompt + 128 generated) x concurrent requests, divided by capacity. Measured peaks match this to within about 1% where every request runs at once (8 requests of 1798 tokens: 15.4k tokens by formula, 15.4k measured).
- Memory is not the limit for this model on this machine. The heaviest case (64 requests of 5278 tokens) used 35% of the cache, about 3 GiB, yet only 50 of the 64 requests ran at once and mean latency rose from 1.05 s to 16 s. Here throughput is limited by scheduling and prefill compute, not by KV capacity. A larger model, a longer context or a smaller cache would reach the capacity limit by the same arithmetic. That was not tested.
- Prefix caching on: requests sharing the prefix reused 99.3% of it and took a median of 33 ms against 76 ms with caching off, about 2.3 times faster. This is 5 requests per case in one run, and each case has one slow outlier (request 3).
- With no sharing (salted prompts), prefix caching changes nothing measurable: peak KV and latency in the scale runs are within about 7% between the two servers.

Caveats.
- One small model, one GPU, eager mode, 2 repetitions, 6 sequential prefix requests. Latencies are relative only.
- The raw-versus-compacted CHIA prompt comparison in kv_profile.py was skipped, because the chia package is not importable on the GB10. Pranav's earlier vLLM benchmark (a GTX 1650 with vLLM 0.6.6) reports about 92% fewer prompt tokens after compaction, from 1226 tokens, but its KV-cache metrics were not captured and its numbers are not comparable. The KV saving from compaction is therefore by the formula above, not measured.

## 12. Cold start (ledger with no prior history)

Question. The ledger arms in sections 8 and 10 were given accurate peaks as warm history. What does it cost when the ledger starts cold and learns from a probe?

Setup. Same workload, caps (4, 5, 6 GB) and cgroup method as section 10, seeds 11 to 14. The ledger runs in cold mode with --probe: one job per size class runs first so the ledger has history, margins 1.15 and 256 MiB. Two probe modes were compared. Serial (the original): the three probe jobs run one after another. Parallel (--probe-parallel, added for this test): the three probe jobs are submitted together. The record field probe_s is the time from the start of the run until the probe finishes; it is included in wall_s. Arms were interleaved per seed (best fixed setting, cold serial, cold parallel), so all three saw the same machine state. The fixed setting is the best kill-free one from section 10: 2 CPUs at 4 GB, 3 CPUs at 5 and 6 GB. Script: stress/probe_sweep.sh. Data: stress/results/ray_probe_seeds11-14.jsonl. Aggregation: stress/agg_caps.py.

Mean wall time in seconds, 4 seeds per cell (difference to fixed, paired, as printed by agg_caps.py):

  cap    fixed   cold serial probe              cold parallel probe
  4 GB   34.4    38.1  (+3.7 +/- 6.9,  1.11x)   32.1  (-2.4 +/- 5.7,  0.93x)
  5 GB   26.1    35.0  (+8.9 +/- 1.0,  1.34x)   29.9  (+3.8 +/- 1.0,  1.15x)
  6 GB   28.5    33.0  (+4.5 +/- 1.9,  1.16x)   26.9  (-1.6 +/- 2.9,  0.94x)

Probe time, mean seconds: serial 15.8 (4 GB), 14.3 (5 GB), 15.8 (6 GB); parallel 8.7, 9.2, 9.4.

All 24 cold runs and all 12 fixed runs were kill-free.

What this shows.
- A cold ledger costs roughly the probe. The serial probe takes about 14 to 16 s of a 33 to 38 s run, and the cold serial wall time is 4 to 9 s above the best fixed setting (1.11x to 1.34x).
- Running the probe jobs together cut the probe to about 9 s. Against the best fixed setting the cold parallel arm was within the pre-set 10% criterion at 4 GB (0.93x) and 6 GB (0.94x) and outside it at 5 GB (1.15x). The serial probe met the criterion at none of the three caps.
- The probe is a one-off cost for a new function. On longer jobs it is a smaller share of the run (section 8).

Earlier cold sweep (not reproduced). A first cold sweep (48 runs, stress/results/ray_cold_firstrun_seeds11-18.jsonl) gave cold wall times of 1.85x to 2.5x the best fixed setting (for example 93 s against 38 s at 4 GB), and one run with a job kill (cap 6 GB, margin 1.0/0, a build-step failure that wasted 12.6 s). In that sweep the fixed arms came from an earlier session and were not interleaved. The probe does not explain the gap, because probe_s is only 14 to 16 s here. The cause is unknown. It was not tested; machine state at that time is a possibility, nothing more. Those numbers are kept as data and are not used as the cold-start result.

Caveats.
- 4 seeds per cell. The cap-4 fixed arm has a standard deviation of 9.4 s, so the cap-4 differences are within noise.
- Short jobs (probe_s divided by 3 is about 5 s per job), so the probe is a large share of the run. Parallel probing relies on the ledger's default reservation for a function it has not seen; 12 runs had no kills, which does not show it is safe for other job mixes.
- The best fixed setting is chosen after the fact (as in section 10), which favours fixed.
