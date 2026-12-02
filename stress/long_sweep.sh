#!/bin/bash
REPO=${REPO:-$HOME/Chia-memory-management}
cd "$REPO" || exit 1
[ -f "$HOME/venvs/chia/bin/activate" ] && source "$HOME/venvs/chia/bin/activate"
export PYTHONPATH=$PWD
REP=${REP:-6}
WD=${WD:-600}
SEEDS=${SEEDS:-"11 12 13 14 15 16 17 18"}
WARM="500:568,1000:1087,1800:1872"
OUT=${OUT:-stress_ray_long.jsonl}
PROGRESS=${PROGRESS:-stress_ray_long.progress}
CMD=${CMD:-"$(which python) stress/ray_stress.py"}
PREFIX=${PREFIX:-"systemd-run --user --scope -q -p MemoryMax=3G -p MemorySwapMax=0 -p OOMPolicy=continue -p RuntimeMaxSec=$WD nice -n 10"}

lines() { [ -f "$OUT" ] && wc -l < "$OUT" || echo 0; }

run_arm() {
  local seed=$1 label=$2; shift 2
  local before; before=$(lines)
  $PREFIX $CMD --deadline-s $((WD - 60)) --repeat $REP --out "$OUT" --seed "$seed" --label "$label" "$@" >/dev/null 2>&1
  if [ "$(lines)" -le "$before" ]; then
    echo "{\"label\": \"$label\", \"seed\": $seed, \"stalled\": true}" >> "$OUT"
    echo "STALLED $label seed $seed $(date +%T)" >> "$PROGRESS"
  fi
  ray stop --force >/dev/null 2>&1; pkill -9 -f "ray::" 2>/dev/null; pkill -9 -f raylet 2>/dev/null
}

for s in $SEEDS; do
  run_arm $s cpus2 --ledger off --cpus 2
  run_arm $s cpus3 --ledger off --cpus 3
  run_arm $s ledger_1.15_256 --ledger warm --warm-peaks "$WARM"
  run_arm $s ledger_1.0_0 --ledger warm --warm-peaks "$WARM" --safety-factor 1.0 --headroom-mib 0
  echo "seed $s done $(date +%T)" >> "$PROGRESS"
done
echo finished >> "$PROGRESS"
