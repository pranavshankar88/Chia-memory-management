"""Score generated ALU RTL across specifications, prompts, and fixed seeds."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from chia.models.context import ObservationMaskPolicy, compact_messages
from run_vllm_kv_benchmark import (
    MODEL,
    RESULTS,
    VLLM_URL,
    post_chat_with_metrics,
    prometheus_metrics,
)


ROOT = Path(__file__).parent
ORACLE_TESTBENCH = ROOT / "toy_design" / "toy_alu_quality_tb.sv"
RAW_RESULTS = Path(
    os.environ.get(
        "VLLM_QUALITY_RESULTS_JSON",
        ROOT / "vllm_quality_seed_matrix.json",
    )
)
VERILATOR = os.environ.get("VERILATOR_BIN", shutil.which("verilator") or "verilator")
SEEDS = (2023112011, 2023112018, 2023120101)
EXPECTED_CHECKS = 262_144
DESIGN_SPECS = {
    0: (
        "operation 0 is 9-bit zero-extended addition; operation 1 is "
        "9-bit subtraction modulo 512; operation 2 is 8-bit XOR zero-extended "
        "to 9 bits; operation 3 is 8-bit AND zero-extended to 9 bits.",
        "2'd0: y = {1'b0, a} + {1'b0, b};\n"
        "  2'd1: y = {1'b0, a} - {1'b0, b};\n"
        "  2'd2: y = {1'b0, (a ^ b)};\n"
        "  default: y = {1'b0, (a & b)};",
    ),
    1: (
        "operation 0 is 9-bit zero-extended addition; operation 1 is 8-bit "
        "XOR zero-extended to 9 bits; operation 2 is 8-bit OR zero-extended "
        "to 9 bits; operation 3 is 9-bit subtraction modulo 512.",
        "2'd0: y = {1'b0, a} + {1'b0, b};\n"
        "  2'd1: y = {1'b0, (a ^ b)};\n"
        "  2'd2: y = {1'b0, (a | b)};\n"
        "  default: y = {1'b0, a} - {1'b0, b};",
    ),
    2: (
        "operation 0 is 8-bit AND zero-extended to 9 bits; operation 1 is "
        "9-bit zero-extended addition; operation 2 is 9-bit subtraction "
        "modulo 512; operation 3 is 8-bit XOR zero-extended to 9 bits.",
        "2'd0: y = {1'b0, (a & b)};\n"
        "  2'd1: y = {1'b0, a} + {1'b0, b};\n"
        "  2'd2: y = {1'b0, a} - {1'b0, b};\n"
        "  default: y = {1'b0, (a ^ b)};",
    ),
}


def build_messages(design_id: int) -> list[dict[str, str]]:
    try:
        specification, rtl_body = DESIGN_SPECS[design_id]
    except KeyError as exc:
        raise ValueError(f"unknown ALU specification variant: {design_id}") from exc
    stale_observations = [
        "Earlier draft, superseded: subtraction saturates at zero and op 2 is OR. "
        + "Old timing notes are not authoritative. " * 35,
        "Old RTL note, superseded: op 0 saturates at 8 bits and op 2 is NOR. "
        + "Do not use this draft. " * 35,
    ]
    latest_observation = (
        f"AUTHORITATIVE FINAL SPECIFICATION for ALU variant {design_id}. "
        "Use this exact combinational body "
        "for toy_alu; it supersedes every earlier note:\n"
        "always_comb begin\n"
        "  case (op)\n"
        f"    {rtl_body}\n"
        "  endcase\n"
        "end\n"
        f"Semantics: {specification}\n"
        "Ports: input logic [7:0] a, input logic [7:0] b, input logic [1:0] "
        "op, output logic [8:0] y. Return a complete module named toy_alu."
    )
    return [
        {
            "role": "system",
            "content": (
                "You generate synthesizable SystemVerilog. Follow the newest "
                "tool observation as the authoritative specification. Output "
                "one module named toy_alu. No comments or prose."
            ),
        },
        {
            "role": "user",
            "content": (
                "Implement the specified combinational 8-bit ALU. Use ports "
                "logic [7:0] a, logic [7:0] b, logic [1:0] op, and "
                "logic [8:0] y. Return the complete module."
            ),
        },
        {"role": "tool", "content": stale_observations[0]},
        {"role": "tool", "content": stale_observations[1]},
        {"role": "tool", "content": latest_observation},
    ]


def extract_rtl(response: str) -> str:
    code_block = re.search(
        r"```(?:systemverilog|verilog)?\s*(.*?)```",
        response,
        flags=re.IGNORECASE | re.DOTALL,
    )
    return code_block.group(1).strip() if code_block else response.strip()


def run_oracle(candidate_source: str, design_id: int) -> dict[str, Any]:
    if not re.search(r"\bmodule\s+toy_alu\b", candidate_source):
        return {
            "compile_passed": False,
            "oracle_passed": False,
            "failure": "response did not contain module toy_alu",
        }

    with tempfile.TemporaryDirectory(prefix="chia-alu-quality-") as temp_dir:
        temp_path = Path(temp_dir)
        candidate_path = temp_path / "candidate.sv"
        build_path = temp_path / "obj_dir"
        candidate_path.write_text(candidate_source + "\n", encoding="utf-8")
        compile_result = subprocess.run(
            [
                VERILATOR,
                "--binary",
                "--build",
                "-j",
                "1",
                "-Wno-fatal",
                "--Mdir",
                str(build_path),
                f"-GSPEC_VARIANT={design_id}",
                "--top-module",
                "toy_alu_quality_tb",
                str(candidate_path),
                str(ORACLE_TESTBENCH),
            ],
            cwd=temp_path,
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
        if compile_result.returncode:
            return {
                "compile_passed": False,
                "oracle_passed": False,
                "failure": "Verilator compilation failed",
                "compile_log_tail": (compile_result.stdout + compile_result.stderr)[
                    -3000:
                ],
            }

        executable = build_path / "Vtoy_alu_quality_tb"
        simulation = subprocess.run(
            [str(executable)],
            cwd=temp_path,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        expected = (
            f"PASS toy_alu_quality variant={design_id} "
            f"checks={EXPECTED_CHECKS}"
        )
        oracle_passed = (
            simulation.returncode == 0 and expected in simulation.stdout
        )
        return {
            "compile_passed": True,
            "oracle_passed": oracle_passed,
            "simulation_exit_code": simulation.returncode,
            "simulation_output": (simulation.stdout + simulation.stderr)[-3000:],
        }


def metric_value(samples: list[dict[str, Any]], metric_name: str) -> float | None:
    values = [
        float(sample["metrics"][metric_name])
        for sample in samples
        if metric_name in sample["metrics"]
        and float(sample["metrics"][metric_name]) >= 0
    ]
    return max(values) if values else None


def run_candidate(
    condition: str,
    design_id: int,
    seed: int,
    messages: list[dict[str, str]],
) -> dict[str, Any]:
    response, elapsed_ms, inflight_samples, sampling_errors = (
        post_chat_with_metrics(
            messages,
            temperature=0.1,
            max_tokens=256,
            seed=seed,
        )
    )
    metrics_after = prometheus_metrics()
    content = str(
        response.get("choices", [{}])[0].get("message", {}).get("content", "")
    )
    candidate_source = extract_rtl(content)
    source_hash = hashlib.sha256(candidate_source.encode()).hexdigest()
    oracle = run_oracle(candidate_source, design_id)
    active_samples = [
        sample
        for sample in inflight_samples
        if sample["metrics"].get("vllm:num_requests_running", 0) > 0
    ]
    return {
        "condition": condition,
        "design_id": design_id,
        "seed": seed,
        "elapsed_ms": elapsed_ms,
        "prompt_chars": sum(len(message["content"]) for message in messages),
        "prompt_tokens": response.get("usage", {}).get("prompt_tokens"),
        "completion_tokens": response.get("usage", {}).get("completion_tokens"),
        "response": content,
        "candidate_source": candidate_source,
        "candidate_sha256": source_hash,
        "oracle": oracle,
        "active_metric_sample_count": len(active_samples),
        "prefix_cache_hit_rate_peak_while_active": metric_value(
            active_samples, "vllm:gpu_prefix_cache_hit_rate"
        ),
        "prefix_cache_hit_rate_after": metrics_after.get(
            "vllm:gpu_prefix_cache_hit_rate"
        ),
        "kv_cache_usage_peak_while_active": metric_value(
            active_samples, "vllm:gpu_cache_usage_perc"
        ),
        "sampling_errors": sampling_errors,
    }


def main() -> None:
    samples = []
    for design_id in DESIGN_SPECS:
        raw_messages = build_messages(design_id)
        compacted_messages = compact_messages(
            raw_messages,
            ObservationMaskPolicy(
                recent_tool_observations=1, max_observation_chars=1500
            ),
        )
        for seed in SEEDS:
            samples.append(
                run_candidate("raw", design_id, seed, raw_messages)
            )
            samples.append(
                run_candidate("compacted", design_id, seed, compacted_messages)
            )

    summary: dict[str, Any] = {
        "model": MODEL,
        "vllm_url": VLLM_URL,
        "temperature": 0.1,
        "seeds": list(SEEDS),
        "design_specs": {
            str(design_id): spec[0] for design_id, spec in DESIGN_SPECS.items()
        },
        "oracle": (
            "Compile candidate toy_alu with Verilator and exhaustively check "
            f"{EXPECTED_CHECKS} operator/input combinations."
        ),
        "expected_prefix_cache": "enabled on the serving process",
        "results_by_condition": {},
        "paired_seed_results": [],
        "samples": samples,
    }
    for condition in ("raw", "compacted"):
        condition_samples = [
            sample for sample in samples if sample["condition"] == condition
        ]
        summary["results_by_condition"][condition] = {
            "candidate_count": len(condition_samples),
            "unique_candidate_count": len(
                {sample["candidate_sha256"] for sample in condition_samples}
            ),
            "compile_pass_count": sum(
                sample["oracle"]["compile_passed"] for sample in condition_samples
            ),
            "oracle_pass_count": sum(
                sample["oracle"]["oracle_passed"] for sample in condition_samples
            ),
            "prompt_sizes_by_design": {
                str(design_id): {
                    "chars": next(
                        sample["prompt_chars"]
                        for sample in condition_samples
                        if sample["design_id"] == design_id
                    ),
                    "tokens": next(
                        sample["prompt_tokens"]
                        for sample in condition_samples
                        if sample["design_id"] == design_id
                    ),
                }
                for design_id in DESIGN_SPECS
            },
            "prefix_cache_hit_rate_after": [
                sample["prefix_cache_hit_rate_after"]
                for sample in condition_samples
            ],
        }
    for design_id in DESIGN_SPECS:
        for seed in SEEDS:
            raw = next(
                sample
                for sample in samples
                if sample["condition"] == "raw"
                and sample["design_id"] == design_id
                and sample["seed"] == seed
            )
            compacted = next(
                sample
                for sample in samples
                if sample["condition"] == "compacted"
                and sample["design_id"] == design_id
                and sample["seed"] == seed
            )
            summary["paired_seed_results"].append(
                {
                    "design_id": design_id,
                    "seed": seed,
                    "raw_candidate_sha256": raw["candidate_sha256"],
                    "compacted_candidate_sha256": compacted["candidate_sha256"],
                    "raw_oracle_passed": raw["oracle"]["oracle_passed"],
                    "compacted_oracle_passed": compacted["oracle"]["oracle_passed"],
                    "quality_parity": (
                        raw["oracle"]["oracle_passed"]
                        == compacted["oracle"]["oracle_passed"]
                    ),
                }
            )

    RAW_RESULTS.parent.mkdir(parents=True, exist_ok=True)
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    RAW_RESULTS.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    markdown_summary = {
        key: value
        for key, value in summary.items()
        if key not in {"samples", "paired_seed_results"}
    }
    markdown_summary["paired_seed_results"] = summary["paired_seed_results"]
    block = (
        "\n## Multi-design oracle-driven RTL quality matrix — 2026-12-02\n\n"
        "Eighteen Qwen generations (three ALU specifications, three seeds, "
        "raw and compacted prompts) were compiled and checked against the "
        "variant-specific exhaustive oracle. Per-request "
        "transcripts and cache metrics are in "
        "`vllm_quality_seed_matrix.json`.\n\n```json\n"
        + json.dumps(markdown_summary, indent=2)
        + "\n```\n"
    )
    with RESULTS.open("a", encoding="utf-8") as results:
        results.write(block)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
