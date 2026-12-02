import json, collections, math, statistics as st, sys
rows = collections.defaultdict(dict); stalled = collections.Counter(); seen = collections.Counter()
for l in open(sys.argv[1]):
    if not l.strip(): continue
    r = json.loads(l); seen[r["label"]] += 1
    if r.get("stalled"): stalled[r["label"]] += 1
    else: rows[r["label"]][r["seed"]] = r
print(f'{"arm":16} {"runs":>4} {"stalled":>7} {"all9":>4} {"kill-free":>9} {"kills":>5} {"wasted s":>8} {"wall":>6} {"sd":>5} {"anon peak":>9}')
for k in seen:
    v = list(rows[k].values()); w = [r["wall_s"] for r in v]
    if not v:
        print(f'{k:16} {seen[k]:4} {stalled[k]:7}   (no completed runs)'); continue
    print(f'{k:16} {seen[k]:4} {stalled[k]:7} {sum(r["completed"]==9 for r in v):4} {sum(r["kills"]==0 for r in v):9} '
          f'{st.mean(r["kills"] for r in v):5.1f} {st.mean(r["wasted_s"] for r in v):8.1f} '
          f'{st.mean(w):6.1f} {(st.stdev(w) if len(w)>1 else 0):5.1f} {st.mean(r["anon_peak_mib"] for r in v):9.0f}')
print("\nstats above exclude stalled runs. A stalled run was killed by the watchdog after producing no result.")
ref = "cpus2"
if ref in rows:
    print(f"\nwall time minus {ref}, paired by seed, seeds where both arms completed (s): mean +/- standard error")
    for k, d in rows.items():
        if k == ref: continue
        seeds = sorted(set(d) & set(rows[ref]))
        if len(seeds) < 2: continue
        dw = [d[s]["wall_s"] - rows[ref][s]["wall_s"] for s in seeds]
        dk = [rows[ref][s]["wasted_s"] - d[s]["wasted_s"] for s in seeds]
        print(f'  {k:16} wall {st.mean(dw):+6.1f} +/- {st.stdev(dw)/math.sqrt(len(dw)):4.1f}   wasted saved {st.mean(dk):+6.1f} per run   (n={len(seeds)})')
