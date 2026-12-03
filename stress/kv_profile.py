#!/usr/bin/env python3
"""KV-cache profile of an OpenAI-compatible vLLM server (old and new metric names).

Experiments (all against a server you start yourself):
  scale       peak KV-cache usage, latency and throughput vs prompt length and concurrency
  prefix      latency and prefix-cache hits for repeated requests sharing a long prefix
  compaction  the CHIA agent prompt, raw vs compacted, at several concurrencies
Run it twice with the server started with and without prefix caching (use --tag).
"""
import argparse, json, re, statistics as st, sys, threading, time, urllib.error, urllib.request

METRIC_RE = re.compile(r'^([a-zA-Z_:][a-zA-Z0-9_:]*)(\{[^}]*\})?\s+(\S+)\s*$')
USAGE_NAMES = ("vllm:kv_cache_usage_perc", "vllm:gpu_cache_usage_perc")


def http_json(url, payload=None, timeout=600):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"} if data else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def scrape(base):
    with urllib.request.urlopen(base + "/metrics", timeout=30) as r:
        text = r.read().decode()
    vals, labels = {}, {}
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        m = METRIC_RE.match(line)
        if not m:
            continue
        name, lab, raw = m.group(1), m.group(2) or "", m.group(3)
        if name.endswith("_created"):
            continue
        try:
            v = float(raw)
        except ValueError:
            continue
        vals[name] = vals.get(name, 0.0) + v
        labels.setdefault(name, lab)
    return vals, labels


def pick(d, names):
    for n in names:
        if n in d:
            return n
    return None


def find_counter(d, key):
    c = [n for n in d if key in n]
    c.sort(key=lambda n: (not n.startswith("vllm:prefix_cache"), not n.endswith("_total"), len(n)))
    return c[0] if c else None


def cache_metrics(vals):
    return {k: v for k, v in vals.items() if "cache" in k}


class Poller(threading.Thread):
    def __init__(self, base, period):
        super().__init__(daemon=True)
        self.base, self.period, self.stop_ev, self.samples = base, period, threading.Event(), []

    def run(self):
        t0 = time.perf_counter()
        while not self.stop_ev.is_set():
            try:
                m, _ = scrape(self.base)
                u = pick(m, USAGE_NAMES)
                self.samples.append((time.perf_counter() - t0, m.get(u) if u else None,
                                     m.get("vllm:num_requests_running"), m.get("vllm:num_requests_waiting")))
            except Exception:
                pass
            self.stop_ev.wait(self.period)


def chat(base, model, messages, max_tokens, ignore_eos):
    payload = {"model": model, "messages": messages, "temperature": 0, "max_tokens": max_tokens, "stream": False}
    if ignore_eos:
        payload["ignore_eos"] = True
    t = time.perf_counter()
    try:
        r = http_json(base + "/v1/chat/completions", payload)
    except urllib.error.HTTPError as e:
        if ignore_eos and e.code == 400:
            payload.pop("ignore_eos")
            r = http_json(base + "/v1/chat/completions", payload)
        else:
            raise
    return r, (time.perf_counter() - t) * 1000


def filler(chars):
    unit = "The quick brown fox jumps over the lazy dog near the old river bank. "
    return (unit * (chars // len(unit) + 1))[:chars]


def wait_idle(base, timeout=90):
    t = time.time()
    while time.time() - t < timeout:
        m, _ = scrape(base)
        if m.get("vllm:num_requests_running", 0) + m.get("vllm:num_requests_waiting", 0) == 0:
            return
        time.sleep(0.3)


def mean(x):
    return st.mean(x) if x else None


def run_batch(a, make_msgs, n):
    wait_idle(a.url)
    poll = Poller(a.url, a.poll_ms / 1000)
    poll.start()
    time.sleep(a.poll_ms / 500)
    results, errs = [None] * n, []

    def worker(i):
        try:
            results[i] = chat(a.url, a.model, make_msgs(i), a.max_tokens, a.ignore_eos)
        except Exception as e:
            errs.append(repr(e)[:200])

    ths = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
    t0 = time.perf_counter()
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    wall = time.perf_counter() - t0
    time.sleep(a.poll_ms / 500)
    poll.stop_ev.set()
    poll.join(2)
    s = poll.samples
    use = [x[1] for x in s if x[1] is not None]
    busy = [x[1] for x in s if x[1] is not None and (x[2] or 0) > 0]
    run = [x[2] for x in s if x[2] is not None]
    wait = [x[3] for x in s if x[3] is not None]
    ok = [r for r in results if r]
    lat = [r[1] for r in ok]
    pt = [(r[0].get("usage") or {}).get("prompt_tokens") or 0 for r in ok]
    ct = [(r[0].get("usage") or {}).get("completion_tokens") or 0 for r in ok]
    return dict(n=n, n_ok=len(ok), n_err=len(errs), errors=errs[:2], wall_s=round(wall, 3),
                prompt_tokens_mean=mean(pt), completion_tokens_mean=mean(ct),
                latency_ms_mean=mean(lat), latency_ms_max=max(lat) if lat else None,
                peak_kv_usage=max(use) if use else None, mean_kv_usage_busy=mean(busy),
                peak_running=max(run) if run else None, peak_waiting=max(wait) if wait else None,
                out_tok_per_s=(sum(ct) / wall) if wall > 0 else None, n_samples=len(s))


def agent_messages():
    return [
        {"role": "system", "content": "You are a hardware design agent. Answer concisely."},
        {"role": "user", "content": "State one safe ALU optimization."},
        {"role": "tool", "content": "Old simulation trace " + "A" * 3000},
        {"role": "tool", "content": "Old synthesis report " + "B" * 3000},
        {"role": "assistant", "content": "I will preserve the interface."},
        {"role": "tool", "content": "Latest result: timing passes at 500 MHz."},
    ]


def load_compaction():
    try:
        from chia.models.context import ObservationMaskPolicy, compact_messages
        return lambda msgs: compact_messages(
            msgs, ObservationMaskPolicy(recent_tool_observations=1, max_observation_chars=1000))
    except Exception as e:
        print("compaction experiment skipped:", repr(e)[:160])
        return None


def to_wire(messages, salt):
    out = []
    for i, m in enumerate(messages):
        role, content = m["role"], m["content"]
        if role == "tool":
            role, content = "user", "Tool output: " + content
        if i == 0 and salt:
            content = f"[{salt}] " + content
        out.append({"role": role, "content": content})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--model", default=None)
    ap.add_argument("--tag", default="run")
    ap.add_argument("--out", default=None)
    ap.add_argument("--ctx-chars", default="2000,8000,24000")
    ap.add_argument("--conc", default="1,8,32,64")
    ap.add_argument("--reps", type=int, default=2)
    ap.add_argument("--max-tokens", type=int, default=128)
    ap.add_argument("--no-ignore-eos", dest="ignore_eos", action="store_false")
    ap.add_argument("--poll-ms", type=int, default=50)
    ap.add_argument("--prefix-chars", type=int, default=12000)
    ap.add_argument("--prefix-requests", type=int, default=6)
    ap.add_argument("--skip", default="", help="comma list of: scale,prefix,compaction")
    a = ap.parse_args()
    a.url = a.url.rstrip("/")
    skip = set(x for x in a.skip.split(",") if x)
    models = http_json(a.url + "/v1/models")["data"]
    if a.model is None:
        a.model = models[0]["id"]
    vals, labels = scrape(a.url)
    cfg_name = next((n for n in labels if n.endswith("cache_config_info")), None)
    cfg = labels.get(cfg_name, "") if cfg_name else ""
    nb = re.search(r'num_gpu_blocks="(\d+)"', cfg)
    bs = re.search(r'block_size="(\d+)"', cfg)
    cap_tokens = int(nb.group(1)) * int(bs.group(1)) if nb and bs else None
    report = dict(tag=a.tag, url=a.url, model=a.model, max_model_len=models[0].get("max_model_len"),
                  kv_capacity_tokens=cap_tokens, cache_config_info=cfg,
                  usage_metric=pick(vals, USAGE_NAMES), cache_metric_names=sorted(cache_metrics(vals)),
                  args=vars(a), scale=[], prefix=[], compaction=[])
    print(f"model {a.model}  usage metric {report['usage_metric']}  KV capacity tokens {cap_tokens}")
    if report["usage_metric"] is None:
        print("WARNING: no KV usage metric found; cache metrics present:", report["cache_metric_names"])
    chat(a.url, a.model, [{"role": "user", "content": "warmup"}], 8, False)
    salt0 = time.time_ns()

    if "scale" not in skip:
        print("\n== scale: prompt length x concurrency ==")
        for L in [int(x) for x in a.ctx_chars.split(",")]:
            for n in [int(x) for x in a.conc.split(",")]:
                for rep in range(a.reps):
                    salt = f"{salt0}-s-{L}-{n}-{rep}"
                    mk = lambda i, L=L, salt=salt: [
                        {"role": "system", "content": f"[{salt}-{i}] You are a helpful assistant."},
                        {"role": "user", "content": filler(L) + " Summarize in one sentence."}]
                    r = run_batch(a, mk, n)
                    r.update(ctx_chars=L, rep=rep)
                    report["scale"].append(r)
                    print(f"L={L:6d} n={n:3d} rep={rep} ptok={r['prompt_tokens_mean']} peakKV={r['peak_kv_usage']} "
                          f"run={r['peak_running']} wait={r['peak_waiting']} lat={r['latency_ms_mean'] and round(r['latency_ms_mean'])}ms "
                          f"tok/s={r['out_tok_per_s'] and round(r['out_tok_per_s'])} err={r['n_err']}")

    if "prefix" not in skip:
        print("\n== prefix reuse: sequential requests sharing one long prefix ==")
        prefix = "Reference document: " + filler(a.prefix_chars)
        for i in range(a.prefix_requests):
            wait_idle(a.url)
            m0, _ = scrape(a.url)
            msgs = [{"role": "system", "content": "You are a helpful assistant."},
                    {"role": "user", "content": prefix + f" Question {i}: reply with the number {i}."}]
            try:
                resp, ms = chat(a.url, a.model, msgs, 16, False)
            except Exception as e:
                print("prefix request failed:", repr(e)[:160])
                break
            m1, _ = scrape(a.url)
            hn, qn = find_counter(m1, "prefix_cache_hits"), find_counter(m1, "prefix_cache_queries")
            dh = m1[hn] - m0.get(hn, 0) if hn else None
            dq = m1[qn] - m0.get(qn, 0) if qn else None
            u = resp.get("usage") or {}
            cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens")
            rec = dict(i=i, latency_ms=ms, prompt_tokens=u.get("prompt_tokens"), cached_tokens=cached,
                       d_hits=dh, d_queries=dq, hit_rate=(dh / dq) if dq else None,
                       counters=[hn, qn], legacy_hit_rate_gauge=m1.get("vllm:gpu_prefix_cache_hit_rate"))
            report["prefix"].append(rec)
            print(f"req {i}: {ms:8.1f} ms ptok={rec['prompt_tokens']} cached={cached} hits/queries={dh}/{dq} "
                  f"legacy_gauge={rec['legacy_hit_rate_gauge']}")

    if "compaction" not in skip:
        compact = load_compaction()
        if compact:
            print("\n== compaction: CHIA agent prompt, raw vs compacted ==")
            raw = agent_messages()
            comp = compact(raw)
            for case, msgs in (("raw", raw), ("compacted", comp)):
                for n in [int(x) for x in a.conc.split(",")]:
                    for rep in range(a.reps):
                        salt = f"{salt0}-c-{case}-{n}-{rep}"
                        mk = lambda i, msgs=msgs, salt=salt: to_wire(msgs, f"{salt}-{i}")
                        r = run_batch(a, mk, n)
                        r.update(case=case, rep=rep, chars=sum(len(m["content"]) for m in msgs))
                        report["compaction"].append(r)
                        print(f"{case:9s} n={n:3d} rep={rep} ptok={r['prompt_tokens_mean']} peakKV={r['peak_kv_usage']} "
                              f"lat={r['latency_ms_mean'] and round(r['latency_ms_mean'])}ms err={r['n_err']}")

    out = a.out or f"kv_profile_{a.tag}.json"
    with open(out, "w") as f:
        json.dump(report, f, indent=1)
    print("\nwrote", out)


if __name__ == "__main__":
    main()
