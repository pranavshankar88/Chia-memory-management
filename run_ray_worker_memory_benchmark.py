"""Collect repeated per-Ray-worker and per-node memory snapshots locally."""

from __future__ import annotations

import json
import os
import statistics
import subprocess
import time
from pathlib import Path
from typing import Any

import ray

from chia.base.ChiaFunction import ChiaFunction, get
from chia.trace.profiler import get_collector, start_collector, stop_collector


ROOT = Path(__file__).parent
RESULTS = ROOT / "ray_worker_memory_samples.json"
ITERATIONS = 8
SIMULATIONS_PER_TASK = 30
DESIGN_BINARY = ROOT / "toy_design" / "obj_dir" / "Vtoy_alu_tb"
MEMORY_PROBE_BYTES = 16 * 1024 * 1024


@ChiaFunction(num_cpus=1)
def run_profiled_alu(
    case: str,
    iteration: int,
    payload_bytes: int,
    simulation_repetitions: int,
) -> dict[str, Any]:
    from chia.trace.profiler import get_profiler

    get_profiler().add_info(
        {
            "benchmark_case": case,
            "benchmark_iteration": iteration,
            "payload_bytes": payload_bytes,
            "simulation_repetitions": simulation_repetitions,
            "worker_pid": os.getpid(),
        }
    )
    payload = bytearray(payload_bytes)
    for offset in range(0, payload_bytes, 4096):
        payload[offset] = iteration & 0xFF
    for _ in range(simulation_repetitions):
        completed = subprocess.run(
            [str(DESIGN_BINARY)],
            check=True,
            capture_output=True,
            text=True,
        )
        if "PASS toy_alu" not in completed.stdout:
            raise AssertionError("Verilator ALU testbench did not report PASS")
    return {
        "passed": True,
        "simulation_repetitions": simulation_repetitions,
        "payload": payload,
    }


def main() -> None:
    ray.init(
        num_cpus=2,
        include_dashboard=False,
        object_store_memory=256 * 1024 * 1024,
        runtime_env={"working_dir": str(ROOT / "chia")},
    )
    try:
        start_collector(log_dir="/tmp/chia-ray-worker-memory")
        cases = (
            ("alu_no_extra_memory", 0),
            ("alu_with_16mib_memory_probe", MEMORY_PROBE_BYTES),
        )
        for case, payload_bytes in cases:
            for start in range(0, ITERATIONS, 2):
                refs = [
                    run_profiled_alu.chia_remote(
                        case,
                        index + 1,
                        payload_bytes,
                        SIMULATIONS_PER_TASK,
                    )
                    for index in range(start, min(start + 2, ITERATIONS))
                ]
                for ref in refs:
                    result = get(ref)
                    if not result["passed"]:
                        raise AssertionError("Ray task did not pass the ALU test")
                    if result["simulation_repetitions"] != SIMULATIONS_PER_TASK:
                        raise AssertionError("Ray task ran an unexpected number of simulations")
                    if len(result["payload"]) != payload_bytes:
                        raise AssertionError(
                            "Ray task returned an unexpected probe size"
                        )
                    del result

        time.sleep(1)
        collector = get_collector()
        if collector is None:
            raise RuntimeError("CHIA profile collector was not available")
        events: list[dict[str, Any]] = ray.get(collector.get_events.remote())
        completions = [
            event
            for event in events
            if event.get("type") == "complete"
            and event.get("func") == "run_profiled_alu"
        ]
        if len(completions) != ITERATIONS * len(cases):
            raise RuntimeError(
                "expected "
                f"{ITERATIONS * len(cases)} profiled tasks, "
                f"found {len(completions)}"
            )

        summaries = {}
        for case, _ in cases:
            case_samples = [
                event
                for event in completions
                if event["extra"]["benchmark_case"] == case
            ]
            worker_rss_deltas = [
                event["extra"]["worker_rss_after_bytes"]
                - event["extra"]["worker_rss_before_bytes"]
                for event in case_samples
            ]
            worker_rss_continuous_peaks = [
                event["extra"]["worker_rss_peak_continuous_bytes"]
                for event in case_samples
            ]
            node_memory_continuous_peaks = [
                event["extra"]["node_memory_peak_continuous_bytes"]
                for event in case_samples
            ]
            node_used_deltas = [
                event["extra"]["memory_after"]["used_bytes"]
                - event["extra"]["memory_before"]["used_bytes"]
                for event in case_samples
            ]
            summaries[case] = {
                "task_count": len(case_samples),
                "worker_count": len(
                    {event["worker_id"] for event in case_samples}
                ),
                "worker_rss_delta_median_bytes": statistics.median(
                    worker_rss_deltas
                ),
                "worker_rss_delta_max_bytes": max(worker_rss_deltas),
                "worker_rss_peak_sampled_max_bytes": max(
                    event["extra"]["worker_rss_peak_sampled_bytes"]
                    for event in case_samples
                ),
                "worker_rss_peak_continuous_max_bytes": max(
                    worker_rss_continuous_peaks
                ),
                "memory_sample_count_median": statistics.median(
                    event["extra"]["memory_sample_count"]
                    for event in case_samples
                ),
                "node_memory_peak_continuous_max_bytes": max(
                    node_memory_continuous_peaks
                ),
                "node_used_delta_median_bytes": statistics.median(
                    node_used_deltas
                ),
                "node_used_delta_min_bytes": min(node_used_deltas),
                "node_used_delta_max_bytes": max(node_used_deltas),
                "node_memory_used_peak_sampled_bytes": max(
                    event["extra"]["memory_peak_bytes"]
                    for event in case_samples
                ),
            }

        result = {
            "workload": "Verilator 8-bit ALU simulation in profiled local Ray tasks",
            "iterations_per_case": ITERATIONS,
            "simulations_per_task": SIMULATIONS_PER_TASK,
            "memory_probe_bytes_per_task": MEMORY_PROBE_BYTES,
            "ray_num_cpus": 2,
            "node_count": len({event["node_id"] for event in completions}),
            "worker_count": len({event["worker_id"] for event in completions}),
            "sampling_method": (
                "worker RSS and host RAM sampled every 20 ms while task runs, "
                "plus task-boundary samples"
            ),
            "case_summaries": summaries,
            "samples": [
                {
                    "case": event["extra"]["benchmark_case"],
                    "iteration": event["extra"]["benchmark_iteration"],
                    "worker_id": event["worker_id"],
                    "worker_pid": event["extra"]["worker_pid"],
                    "node_id": event["node_id"],
                    "worker_rss_before_bytes": event["extra"][
                        "worker_rss_before_bytes"
                    ],
                    "worker_rss_after_bytes": event["extra"][
                        "worker_rss_after_bytes"
                    ],
                    "worker_rss_peak_sampled_bytes": event["extra"][
                        "worker_rss_peak_sampled_bytes"
                    ],
                    "worker_rss_peak_continuous_bytes": event["extra"][
                        "worker_rss_peak_continuous_bytes"
                    ],
                    "node_memory_peak_continuous_bytes": event["extra"][
                        "node_memory_peak_continuous_bytes"
                    ],
                    "memory_sample_count": event["extra"][
                        "memory_sample_count"
                    ],
                    "memory_sampling_interval_seconds": event["extra"][
                        "memory_sampling_interval_seconds"
                    ],
                    "node_memory_before": event["extra"]["memory_before"],
                    "node_memory_after": event["extra"]["memory_after"],
                    "node_memory_peak_sampled_bytes": event["extra"][
                        "memory_peak_bytes"
                    ],
                    "exec_time_s": event["exec_time_s"],
                }
                for event in sorted(
                    completions,
                    key=lambda item: (
                        item["extra"]["benchmark_case"],
                        item["extra"]["benchmark_iteration"],
                    ),
                )
            ],
        }
        RESULTS.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(result, indent=2))
    finally:
        stop_collector()
        ray.shutdown()


if __name__ == "__main__":
    main()
