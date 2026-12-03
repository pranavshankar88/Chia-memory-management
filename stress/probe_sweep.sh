#!/bin/bash
REPO=${REPO:-$HOME/Chia-memory-management}
cd "$REPO" || exit 1
[ -f "$HOME/venvs/chia/bin/activate" ] && source "$HOME/venvs/chia/bin/activate"
export PYTHONPATH=$PWD
if pgrep -f "stress/ray_stress.py" >/dev/null; then echo "ray_stress already running, abort"; exit 1; fi
WD=${WD:-420}
SEEDS=${SEEDS:-"11 12 13 14 15 16 17 18"}
CAPS=${CAPS:-"4 5 6"}
OUT=${OUT:-stress_ray_cold.jsonl}
PROGRESS=${PROGRESS:-stress_ray_cold.progress}
CMD=${CMD:-"$(which python) stress/ray_stress.py"}
PREFIX=${PREFIX:-"systemd-run --user --scope -q"}

lines() { [ -f "$OUT" ] && wc -l < "$OUT" || echo 0; }
avail_gb() { awk '/MemAvailable/{printf "%d", $2/1048576}' /proc/meminfo; }

run_arm() {   # run_arm <cap_gb> <seed> <label> <args...>
  local cap=$1 seed=$2 label=$3; shift 3
  local before; before=$(lines)
  $PREFIX -p MemoryMax=${cap}G -p MemorySwapMax=0 -p OOMPolicy=continue -p RuntimeMaxSec=$WD nice -n 10 \
    $CMD --deadline-s $((WD - 60)) --out "$OUT" --seed "$seed" --label "cap${cap}_${label}" "$@" >/dev/null 2>&1
  if [ "$(lines)" -le "$before" ]; then
    echo "{\"label\": \"cap${cap}_${label}\", \"seed\": $seed, \"stalled\": true}" >> "$OUT"
    echo "STALLED cap${cap}_${label} seed $seed $(date +%T)" >> "$PROGRESS"
  fi
  ray stop --force >/dev/null 2>&1; pkill -9 -f "ray::" 2>/dev/null; pkill -9 -f raylet 2>/dev/null
}

for cap in $CAPS; do
  av=$(avail_gb); av=${av:-0}
  if [ "$av" -lt $((cap + 2)) ]; then echo "SKIP cap ${cap}G (only ${av} GB available) $(date +%T)" >> "$PROGRESS"; continue; fi
  if [ "$cap" -eq 4 ]; then c=2; else c=3; fi
  for s in $SEEDS; do
    run_arm $cap $s cpus$c --ledger off --cpus $c
    run_arm $cap $s ledgercold_1.15_256 --ledger cold --probe
    run_arm $cap $s ledgercold_par_1.15_256 --ledger cold --probe --probe-parallel
    echo "cap ${cap}G seed $s done $(date +%T)" >> "$PROGRESS"
  done
done
echo finished >> "$PROGRESS"
