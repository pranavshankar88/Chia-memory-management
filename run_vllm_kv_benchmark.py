"""Measure vLLM latency, VRAM, and GPU KV-cache metrics for raw/compacted prompts."""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from chia.models.context import ObservationMaskPolicy, compact_messages


VLLM_URL = os.environ.get("VLLM_URL", "http://127.0.0.1:8000").rstrip("/")
MODEL = os.environ.get("VLLM_MODEL", "Qwen/Qwen2.5-0.5B-Instruct")
REPETITIONS = int(os.environ.get("VLLM_REPETITIONS", "5"))
RESULTS = Path(
    os.environ.get("VLLM_RESULTS_MD", Path(__file__).with_name("results.md"))
)
RAW_RESULTS = Path(
    os.environ.get(
        "VLLM_KV_RESULTS_JSON",
        Path(__file__).with_name("vllm_kv_ab_samples.json"),
    )
)
METRICS_SAMPLE_INTERVAL_S = float(
    os.environ.get("VLLM_METRICS_SAMPLE_INTERVAL_S", "0.1")
)


def get_json(path: str) -> dict[str, object]:
    with urllib.request.urlopen(f"{VLLM_URL}{path}", timeout=30) as response:
        return json.load(response)


def post_chat(
    messages: list[dict[str, str]],
    *,
    temperature: float = 0,
    max_tokens: int = 32,
    seed: int | None = None,
) -> tuple[dict[str, object], float]:
    payload = {
        "model": MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }
    if seed is not None:
        payload["seed"] = seed
    request = urllib.request.Request(
        f"{VLLM_URL}/v1/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    started = time.perf_counter()
    with urllib.request.urlopen(request, timeout=180) as response:
        data = json.load(response)
    elapsed_ms = (time.perf_counter() - started) * 1000
    return data, elapsed_ms


def post_chat_with_metrics(
    messages: list[dict[str, str]],
    *,
    temperature: float = 0,
    max_tokens: int = 32,
    seed: int | None = None,
) -> tuple[dict[str, object], float, list[dict[str, Any]], list[str]]:
    stop_sampling = threading.Event()
    metrics_samples: list[dict[str, Any]] = []
    sampling_errors: list[str] = []

    def sample_metrics() -> None:
        while not stop_sampling.is_set():
            try:
                metrics = prometheus_metrics()
            except (TimeoutError, urllib.error.URLError) as exc:
                sampling_errors.append(f"{type(exc).__name__}: {exc}")
            else:
                metrics_samples.append(
                    {"timestamp": time.time(), "metrics": metrics}
                )
            stop_sampling.wait(METRICS_SAMPLE_INTERVAL_S)

    sampler = threading.Thread(
        target=sample_metrics,
        name="vllm-request-metrics",
        daemon=True,
    )
    sampler.start()
    try:
        response, elapsed_ms = post_chat(
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
            seed=seed,
        )
    finally:
        stop_sampling.set()
        sampler.join()
    return response, elapsed_ms, metrics_samples, sampling_errors


def gpu_snapshot() -> dict[str, object] | None:
    try:
        output = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.used,memory.total,utilization.gpu",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        name, used, total, utilization = [part.strip() for part in output.split(",")]
        return {
            "name": name,
            "memory_used_mib": int(used),
            "memory_total_mib": int(total),
            "gpu_utilization_percent": int(utilization),
        }
    except (OSError, subprocess.CalledProcessError):
        return None


def prometheus_metrics() -> dict[str, float | int]:
    with urllib.request.urlopen(f"{VLLM_URL}/metrics", timeout=30) as response:
        text = response.read().decode()

    result: dict[str, float | int] = {}
    for name in (
        "vllm:gpu_cache_usage_perc",
        "vllm:gpu_prefix_cache_hit_rate",
        "vllm:num_requests_running",
        "vllm:num_requests_waiting",
    ):
        pattern = re.compile(rf"^{re.escape(name)}(?:\{{[^}}]*\}})?\s+([^\s]+)$", re.M)
        match = pattern.search(text)
        if match:
            value = match.group(1)
            try:
                result[name] = float(value)
            except ValueError:
                result[name] = value  # type: ignore[assignment]
    return result


def make_messages() -> list[dict[str, str]]:
    return [
        {"role": "system", "content": "You are a hardware design agent. Answer concisely."},
        {"role": "user", "content": "State one safe ALU optimization."},
        {"role": "tool", "content": "Old simulation trace " + "A" * 3000},
        {"role": "tool", "content": "Old synthesis report " + "B" * 3000},
        {"role": "assistant", "content": "I will preserve the interface."},
        {"role": "tool", "content": "Latest result: timing passes at 500 MHz."},
    ]


def run_case(name: str, messages: list[dict[str, str]]) -> dict[str, object]:
    samples: list[dict[str, object]] = []
    for iteration in range(1, REPETITIONS + 1):
        gpu_before = gpu_snapshot()
        metrics_before = prometheus_metrics()
        response, elapsed_ms, inflight_metrics, sampling_errors = (
            post_chat_with_metrics(messages)
        )
        gpu_after = gpu_snapshot()
        metrics_after = prometheus_metrics()
        usage = response.get("usage", {})
        message = response.get("choices", [{}])[0].get("message", {})
        active_metrics = [
            sample
            for sample in inflight_metrics
            if sample["metrics"].get("vllm:num_requests_running", 0) > 0
        ]
        cache_usage = [
            float(sample["metrics"]["vllm:gpu_cache_usage_perc"])
            for sample in active_metrics
            if "vllm:gpu_cache_usage_perc" in sample["metrics"]
        ]
        samples.append(
            {
                "iteration": iteration,
                "elapsed_ms": elapsed_ms,
                "prompt_tokens": usage.get("prompt_tokens"),
                "completion_tokens": usage.get("completion_tokens"),
                "response": message.get("content", ""),
                "gpu_before": gpu_before,
                "gpu_after": gpu_after,
                "metrics_before": metrics_before,
                "metrics_after": metrics_after,
                "inflight_metrics": inflight_metrics,
                "active_sample_count": len(active_metrics),
                "cache_usage_peak_while_active": (
                    max(cache_usage) if cache_usage else None
                ),
                "sampling_errors": sampling_errors,
            }
        )
    latencies = [float(sample["elapsed_ms"]) for sample in samples]
    prompt_tokens = [int(sample["prompt_tokens"]) for sample in samples]
    return {
        "case": name,
        "message_chars": sum(len(message["content"]) for message in messages),
        "prompt_tokens": prompt_tokens[0],
        "samples": samples,
        "mean_latency_ms": sum(latencies) / len(latencies),
        "median_latency_ms": sorted(latencies)[len(latencies) // 2],
        "p95_latency_ms": sorted(latencies)[
            max(0, int(len(latencies) * 0.95) - 1)
        ],
        "active_sample_count": sum(
            int(sample["active_sample_count"]) for sample in samples
        ),
        "cache_usage_peak_while_active": max(
            (
                float(sample["cache_usage_peak_while_active"])
                for sample in samples
                if sample["cache_usage_peak_while_active"] is not None
            ),
            default=None,
        ),
    }


def main() -> None:
    if REPETITIONS <= 0:
        raise ValueError("VLLM_REPETITIONS must be positive")
    if METRICS_SAMPLE_INTERVAL_S <= 0:
        raise ValueError("VLLM_METRICS_SAMPLE_INTERVAL_S must be positive")
    raw_messages = make_messages()
    compacted_messages = compact_messages(
        raw_messages,
        ObservationMaskPolicy(recent_tool_observations=1, max_observation_chars=1000),
    )
    raw = run_case("baseline_raw_prompt", raw_messages)
    compacted = run_case("optimized_compacted_prompt", compacted_messages)
    report = {
        "server": "vllm 0.6.6.post1",
        "model": MODEL,
        "repetitions": REPETITIONS,
        "metrics_sample_interval_s": METRICS_SAMPLE_INTERVAL_S,
        "gpu_initial": gpu_snapshot(),
        "raw": raw,
        "compacted": compacted,
        "prompt_character_reduction_percent": (
            1 - compacted["message_chars"] / raw["message_chars"]
        ) * 100,
        "prompt_token_reduction_percent": (
            1 - compacted["prompt_tokens"] / raw["prompt_tokens"]
        ) * 100,
    }
    RAW_RESULTS.parent.mkdir(parents=True, exist_ok=True)
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    RAW_RESULTS.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    summary = {
        key: value
        for key, value in report.items()
        if key not in {"raw", "compacted"}
    }
    for case_name, case in (("raw", raw), ("compacted", compacted)):
        summary[case_name] = {
            key: value
            for key, value in case.items()
            if key != "samples"
        }
        summary[case_name]["samples"] = [
            {
                key: value
                for key, value in sample.items()
                if key != "inflight_metrics"
            }
            for sample in case["samples"]
        ]
    block = (
        "\n## In-flight vLLM raw/compacted KV-cache A/B\n\n"
        "Full 100 ms Prometheus time series are in "
        "`vllm_kv_ab_samples.json`.\n\n```json\n"
        + json.dumps(summary, indent=2)
        + "\n```\n"
    )
    with RESULTS.open("a", encoding="utf-8") as results:
        results.write(block)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
