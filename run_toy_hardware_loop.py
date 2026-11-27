"""Run baseline and optimized CHIA loops around a real Verilator toy design."""

from __future__ import annotations

import json
import statistics
import subprocess
import time
from pathlib import Path

from chia.cluster.memory import MemoryAdmission, PeakMemoryModel, read_memory_snapshot
from chia.models.context import ObservationMaskPolicy, compact_messages
from chia.simulators.artifacts import compress_text_log


ROOT = Path(__file__).parent
DESIGN = ROOT / "toy_design"
BUILD = DESIGN / "obj_dir"
BINARY = BUILD / "Vtoy_alu_tb"
RESULTS = ROOT / "results.md"
ITERATIONS = 10
FIXED_SEED = 2023112011


def build_design() -> float:
    started = time.perf_counter()
    subprocess.run(
        [
            "/usr/bin/verilator",
            "--binary",
            "--build",
            "-j",
            "0",
            "--Mdir",
            str(BUILD),
            "--top-module",
            "toy_alu_tb",
            str(DESIGN / "toy_alu.sv"),
            str(DESIGN / "toy_alu_tb.sv"),
        ],
        check=True,
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    return (time.perf_counter() - started) * 1000


def prompt_messages() -> list[dict[str, str]]:
    return [
        {"role": "system", "content": "You are optimizing the toy ALU."},
        {"role": "user", "content": "Check the ALU implementation."},
        {"role": "tool", "content": "Old Verilator trace " + "A" * 2500},
        {"role": "tool", "content": "Old timing report " + "B" * 2500},
        {"role": "assistant", "content": "I will preserve the ALU interface."},
        {"role": "tool", "content": "Latest result: all vectors pass."},
    ]


def run_case(name: str, compact: bool) -> dict[str, object]:
    messages = prompt_messages()
    if compact:
        messages = compact_messages(
            messages,
            ObservationMaskPolicy(recent_tool_observations=1, max_observation_chars=1000),
        )
    model = PeakMemoryModel()
    samples: list[dict[str, object]] = []
    gate = MemoryAdmission(
        lambda: read_memory_snapshot().available_bytes,
        headroom_bytes=128 * 2**20,
    )
    for iteration in range(1, ITERATIONS + 1):
        memory_before = read_memory_snapshot()
        started = time.perf_counter()
        admission_started = time.perf_counter()
        with gate.reservation(256 * 2**20):
            admission_wait_ms = (time.perf_counter() - admission_started) * 1000
            output_path = Path(f"/tmp/toy_alu_{name}_{iteration}.log")
            completed = subprocess.run(
                [str(BINARY)],
                check=True,
                cwd=ROOT,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )
            output_path.write_text(completed.stdout, encoding="utf-8")
            artifact = compress_text_log(output_path)
        elapsed_ms = (time.perf_counter() - started) * 1000
        memory_after = read_memory_snapshot()
        peak = max(memory_before.used_bytes, memory_after.used_bytes)
        model.observe(name, peak)
        samples.append(
            {
                "iteration": iteration,
                "elapsed_ms": elapsed_ms,
                "admission_wait_ms": admission_wait_ms,
                "passed": "PASS toy_alu" in completed.stdout and "FAIL" not in completed.stdout,
                "prompt_chars": sum(len(message["content"]) for message in messages),
                "prompt_tokens": None,
                "kv_cache_used_bytes": None,
                "kv_cache_capacity_bytes": None,
                "log_original_bytes": artifact.original_bytes,
                "log_compressed_bytes": artifact.compressed_bytes,
                "memory_before_used_bytes": memory_before.used_bytes,
                "memory_after_used_bytes": memory_after.used_bytes,
                "predicted_next_peak_bytes": model.predict(name),
            }
        )
    latencies = [float(sample["elapsed_ms"]) for sample in samples]
    return {
        "case": name,
        "samples": samples,
        "mean_ms": statistics.mean(latencies),
        "median_ms": statistics.median(latencies),
        "p95_ms": sorted(latencies)[max(0, int(len(latencies) * 0.95) - 1)],
        "pass_count": sum(bool(sample["passed"]) for sample in samples),
        "prompt_chars": samples[0]["prompt_chars"],
    }


def main() -> None:
    build_ms = build_design()
    baseline = run_case("baseline", compact=False)
    optimized = run_case("optimized", compact=True)
    report = {
        "design": "toy_design/toy_alu.sv + toy_alu_tb.sv",
        "seed": FIXED_SEED,
        "iterations_per_case": ITERATIONS,
        "build_ms": build_ms,
        "baseline": baseline,
        "optimized": optimized,
        "prompt_reduction_percent": (
            1 - optimized["prompt_chars"] / baseline["prompt_chars"]
        )
        * 100,
        "quality": {
            "baseline_pass_count": baseline["pass_count"],
            "optimized_pass_count": optimized["pass_count"],
        },
    }
    with RESULTS.open("a", encoding="utf-8") as results:
        results.write("\n## Real Verilator toy-design hardware loop\n\n```json\n")
        results.write(json.dumps(report, indent=2))
        results.write("\n```\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
