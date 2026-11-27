"""Compare raw and compacted prompts against the local Ollama model."""

from __future__ import annotations

import json
import subprocess
import time
import urllib.request
from pathlib import Path

from chia.models.context import ObservationMaskPolicy, compact_messages


MODEL = "qwen2.5:0.5b"
OLLAMA_URL = "http://127.0.0.1:11434"
REPETITIONS = 5
RESULTS_PATH = Path(__file__).with_name("results.md")


def gpu_snapshot() -> dict[str, int | str] | None:
    try:
        output = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return None
    name, used, total = [part.strip() for part in output.split(",", 2)]
    return {"name": name, "memory_used_mib": int(used), "memory_total_mib": int(total)}


def post_json(endpoint: str, payload: dict[str, object]) -> dict[str, object]:
    request = urllib.request.Request(
        f"{OLLAMA_URL}{endpoint}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=180) as response:
        return json.load(response)


def make_messages() -> list[dict[str, str]]:
    return [
        {
            "role": "system",
            "content": "You are a hardware design agent. Answer concisely.",
        },
        {"role": "user", "content": "State one safe ALU optimization."},
        {"role": "tool", "content": "Old simulation trace " + "A" * 3000},
        {"role": "tool", "content": "Old synthesis report " + "B" * 3000},
        {"role": "assistant", "content": "I will preserve the interface."},
        {
            "role": "tool",
            "content": "Latest result: timing passes at 500 MHz.",
        },
    ]


def run_case(name: str, messages: list[dict[str, str]]) -> dict[str, object]:
    samples: list[dict[str, object]] = []
    for iteration in range(1, REPETITIONS + 1):
        gpu_before = gpu_snapshot()
        started = time.perf_counter()
        response = post_json(
            "/api/chat",
            {
                "model": MODEL,
                "messages": messages,
                "stream": False,
                "keep_alive": "10m",
                "options": {"temperature": 0, "num_predict": 32},
            },
        )
        elapsed_ms = (time.perf_counter() - started) * 1000
        gpu_after = gpu_snapshot()
        samples.append(
            {
                "iteration": iteration,
                "elapsed_ms": elapsed_ms,
                "prompt_eval_count": response.get("prompt_eval_count"),
                "eval_count": response.get("eval_count"),
                "gpu_before": gpu_before,
                "gpu_after": gpu_after,
                "response": response.get("message", {}).get("content", ""),
            }
        )
    latencies = [float(sample["elapsed_ms"]) for sample in samples]
    return {
        "case": name,
        "message_chars": sum(len(message["content"]) for message in messages),
        "samples": samples,
        "mean_latency_ms": sum(latencies) / len(latencies),
        "min_latency_ms": min(latencies),
        "max_latency_ms": max(latencies),
    }


def main() -> None:
    raw_messages = make_messages()
    compacted_messages = compact_messages(
        raw_messages,
        ObservationMaskPolicy(recent_tool_observations=1, max_observation_chars=1000),
    )
    raw = run_case("baseline_raw_prompt", raw_messages)
    optimized = run_case("optimized_compacted_prompt", compacted_messages)
    report = {
        "model": MODEL,
        "repetitions": REPETITIONS,
        "gpu_initial": gpu_snapshot(),
        "baseline": raw,
        "optimized": optimized,
        "latency_change_percent": (
            (optimized["mean_latency_ms"] - raw["mean_latency_ms"])
            / raw["mean_latency_ms"]
            * 100
        ),
        "prompt_reduction_percent": (
            1 - optimized["message_chars"] / raw["message_chars"]
        )
        * 100,
        "quality_check": "responses were captured; this is not a hardware pass/fail oracle",
    }
    block = "\n## Ollama GPU latency comparison\n\n```json\n" + json.dumps(
        report, indent=2
    ) + "\n```\n"
    with RESULTS_PATH.open("a", encoding="utf-8") as results:
        results.write(block)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
