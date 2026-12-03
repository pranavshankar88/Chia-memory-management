import json, collections, math, statistics as st, sys, re
rows = collections.defaultdict(dict); seen = collections.Counter(); stalled = collections.Counter()
for l in open(sys.argv[1]):
    if not l.strip():
        continue
    r = json.loads(l)
    seen[r["label"]] += 1
    if r.get("stalled"):
        stalled[r["label"]] += 1
    else:
        rows[r["label"]][r["seed"]] = r
caps = sorted({int(re.match(r"cap(\d+)_", k).group(1)) for k in seen})
M = lambda x: st.mean(x) if x else float("nan")
for cap in caps:
    arms = [k for k in seen if k.startswith(f"cap{cap}_")]
    print(f"\n=== cap {cap} GB ===")
    print(f'{"arm":22} {"runs":>4} {"stall":>5} {"all":>4} {"kill-free":>9} {"kills":>5} {"wasted":>6} {"wall":>6} {"sd":>5} {"conc":>4} {"anon":>5}')
    for k in arms:
        v = list(rows[k].values()); w = [r["wall_s"] for r in v]
        if not v:
            print(f"{k:22} {seen[k]:4} {stalled[k]:5}  (none completed)"); continue
        print(f'{k:22} {seen[k]:4} {stalled[k]:5} {sum(r["completed"]==r["jobs"] for r in v):4} {sum(r["kills"]==0 for r in v):9} '
              f'{M([r["kills"] for r in v]):5.1f} {M([r["wasted_s"] for r in v]):6.1f} {M(w):6.1f} {(st.stdev(w) if len(w)>1 else 0):5.1f} '
              f'{M([r["max_concurrent"] for r in v]):4.1f} {M([r["anon_peak_mib"] for r in v]):5.0f}')
    fixed = [k for k in arms if "_cpus" in k]
    safe = [k for k in fixed if stalled[k] == 0 and rows[k] and all(r["completed"] == r["jobs"] and r["kills"] == 0 for r in rows[k].values())]
    if not safe:
        print("no fixed setting was kill-free in every run at this cap"); best = None
    else:
        best = min(safe, key=lambda k: M([r["wall_s"] for r in rows[k].values()]))
        print(f"best kill-free fixed setting: {best}")
    for k in [a for a in arms if "ledger" in a]:
        v = rows[k]
        clean = stalled[k] == 0 and v and all(r["completed"] == r["jobs"] and r["kills"] == 0 for r in v.values())
        msg = f"  {k}: {'kill-free in every run' if clean else 'NOT kill-free in every run'}"
        if best:
            sd = sorted(set(v) & set(rows[best]))
            if len(sd) >= 2:
                d = [v[s]["wall_s"] - rows[best][s]["wall_s"] for s in sd]
                ratio = M([v[s]["wall_s"] for s in sd]) / M([rows[best][s]["wall_s"] for s in sd])
                msg += f"; wall vs {best}: {st.mean(d):+.1f} +/- {st.stdev(d)/math.sqrt(len(d)):.1f} s (ratio {ratio:.2f}, n={len(sd)}); within 10%: {'yes' if ratio <= 1.10 else 'no'}"
        print(msg)
