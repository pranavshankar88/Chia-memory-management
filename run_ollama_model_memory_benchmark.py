"""Compare Ollama model memory and request metrics on one fixed prompt workload."""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_BIN = Path(
    os.environ.get(
        "OLLAMA_BIN", "/home/pranav/.local/tools/ollama/bin/ollama"
    )
)
MODELS = ("qwen2.5:0.5b", "qwen2.5:1.5b", "smollm2:1.7b")
REPETITIONS = 5
SAMPLE_INTERVAL_S = 0.1
NUM_CTX = 2048
NUM_PREDICT = 32
OUTPUT = Path(__file__).with_name("ollama_model_memory_samples.json")
SERVER_LOG = Path(
    os.environ.get(
        "OLLAMA_SERVER_LOG",
        str(Path(__file__).with_name("ollama_multimodel_server.log")),
    )
)


def get_json(path: str) -> dict[str, Any]:
    with urllib.request.urlopen(f"{OLLAMA_URL}{path}", timeout=30) as response:
        return json.load(response)


def post_json(path: str, payload: dict[str, Any]) -> dict[str, Any]:
    request = urllib.request.Request(
        f"{OLLAMA_URL}{path}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=300) as response:
        return json.load(response)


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
    return {
        "name": name,
        "memory_used_mib": int(used),
        "memory_total_mib": int(total),
    }


def ollama_process_rss() -> dict[str, Any]:
    processes: list[dict[str, int | str]] = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            command = (entry / "cmdline").read_bytes().replace(b"\0", b" ").decode()
            status = (entry / "status").read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if not command:
            continue
        executable = Path(command.split()[0]).name.lower()
        if executable not in {"ollama", "llama-server"}:
            continue
        rss_line = next(
            (line for line in status.splitlines() if line.startswith("VmRSS:")),
            None,
        )
        if rss_line is None:
            continue
        rss_kib = int(rss_line.split()[1])
        processes.append(
            {
                "pid": int(entry.name),
                "role": (
                    "model_runner"
                    if executable == "llama-server" and "--model" in command
                    else "ollama_server"
                    if executable == "ollama" and "serve" in command
                    else "helper"
                ),
                "command": command.strip(),
                "rss_kib": rss_kib,
            }
        )
    return {
        "processes": processes,
        "total_rss_kib": sum(int(process["rss_kib"]) for process in processes),
        "runner_rss_kib": sum(
            int(process["rss_kib"])
            for process in processes
            if process["role"] == "model_runner"
        ),
    }


def loaded_models() -> list[dict[str, Any]]:
    return get_json("/api/ps").get("models", [])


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


def sample_request(
    model: str, messages: list[dict[str, str]]
) -> tuple[dict[str, Any], float, list[dict[str, Any]], list[str]]:
    stop_sampling = threading.Event()
    samples: list[dict[str, Any]] = []
    errors: list[str] = []

    def sample() -> None:
        while not stop_sampling.is_set():
            timestamp = time.time()
            try:
                ps_models = loaded_models()
            except (TimeoutError, urllib.error.URLError) as exc:
                errors.append(f"api/ps: {type(exc).__name__}: {exc}")
                ps_models = []
            samples.append(
                {
                    "timestamp": timestamp,
                    "gpu": gpu_snapshot(),
                    "ollama": ollama_process_rss(),
                    "loaded_models": ps_models,
                }
            )
            stop_sampling.wait(SAMPLE_INTERVAL_S)

    sampler = threading.Thread(target=sample, name="ollama-memory-sampler", daemon=True)
    sampler.start()
    started = time.perf_counter()
    try:
        response = post_json(
            "/api/chat",
            {
                "model": model,
                "messages": messages,
                "stream": False,
                "keep_alive": "10m",
                "options": {
                    "temperature": 0,
                    "seed": 20261202,
                    "num_ctx": NUM_CTX,
                    "num_predict": NUM_PREDICT,
                },
            },
        )
    finally:
        elapsed_ms = (time.perf_counter() - started) * 1000
        stop_sampling.set()
        sampler.join()
    return response, elapsed_ms, samples, errors


def model_details(model: str) -> dict[str, Any]:
    details = post_json("/api/show", {"model": model})
    model_info = details.get("model_info", {})
    tag_details = details.get("details", {})
    return {
        "license": model_info.get("general.license"),
        "parameter_count": model_info.get("general.parameter_count"),
        "parameter_size": model_info.get("general.size_label"),
        "quantization": tag_details.get("quantization_level"),
        "architecture": model_info.get("general.architecture"),
        "model_info": {
            key: value
            for key, value in model_info.items()
            if any(
                key.endswith(suffix)
                for suffix in (
                    "block_count",
                    "attention.head_count",
                    "attention.head_count_kv",
                    "embedding_length",
                    "context_length",
                )
            )
        },
        "license_text": details.get("license"),
    }


def kv_geometry(metadata: dict[str, Any]) -> dict[str, int | str] | None:
    model_info = metadata["model_info"]
    architecture = metadata.get("architecture")
    if not architecture:
        return None
    fields = {
        key.rsplit(".", 1)[-1]: value
        for key, value in model_info.items()
        if key.startswith(f"{architecture}.")
    }
    try:
        layers = int(fields["block_count"])
        heads = int(fields["head_count"])
        kv_heads = int(fields["head_count_kv"])
        embedding = int(fields["embedding_length"])
    except (KeyError, TypeError, ValueError):
        return None
    if heads == 0 or embedding % heads:
        return None
    head_dim = embedding // heads
    return {
        "layers": layers,
        "attention_heads": heads,
        "kv_heads": kv_heads,
        "head_dim": head_dim,
        "kv_bytes_per_token_f16": layers * 2 * kv_heads * head_dim * 2,
    }


def unload(model: str) -> None:
    subprocess.run(
        [str(OLLAMA_BIN), "stop", model],
        check=True,
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "OLLAMA_HOST": OLLAMA_URL,
            "OLLAMA_MODELS": "/home/pranav/.local/share/ollama",
        },
    )


def summarize(samples: list[dict[str, Any]]) -> dict[str, Any]:
    gpu_values = [
        sample["gpu"]["memory_used_mib"]
        for sample in samples
        if sample["gpu"] is not None
    ]
    rss_values = [
        sample["ollama"]["total_rss_kib"]
        for sample in samples
        if sample["ollama"]["processes"]
    ]
    runner_rss_values = [
        sample["ollama"]["runner_rss_kib"]
        for sample in samples
        if sample["ollama"]["runner_rss_kib"]
    ]
    vram_values = [
        int(model.get("size_vram", 0))
        for sample in samples
        for model in sample["loaded_models"]
    ]
    return {
        "sample_count": len(samples),
        "peak_gpu_used_mib": max(gpu_values, default=None),
        "peak_ollama_process_rss_kib": max(rss_values, default=None),
        "peak_model_runner_rss_kib": max(runner_rss_values, default=None),
        "peak_ollama_reported_size_vram_bytes": max(vram_values, default=None),
    }


def run_model(
    model: str,
    messages: list[dict[str, str]],
    tag_metadata: dict[str, Any],
) -> dict[str, Any]:
    unloaded = get_json("/api/ps").get("models", [])
    if unloaded:
        for loaded in unloaded:
            unload(loaded["name"])
    baseline = {
        "gpu": gpu_snapshot(),
        "ollama": ollama_process_rss(),
        "loaded_models": loaded_models(),
    }
    metadata = model_details(model)
    metadata["model_file_size_bytes"] = tag_metadata["size"]
    metadata["model_digest"] = tag_metadata["digest"]
    geometry = kv_geometry(metadata)
    server_log_start = SERVER_LOG.stat().st_size if SERVER_LOG.exists() else 0

    warmup, warmup_ms, warmup_samples, warmup_errors = sample_request(model, messages)
    repetitions: list[dict[str, Any]] = []
    for iteration in range(1, REPETITIONS + 1):
        response, elapsed_ms, samples, errors = sample_request(model, messages)
        repetitions.append(
            {
                "iteration": iteration,
                "elapsed_ms": elapsed_ms,
                "prompt_eval_count": response.get("prompt_eval_count"),
                "eval_count": response.get("eval_count"),
                "load_duration_ns": response.get("load_duration"),
                "prompt_eval_duration_ns": response.get("prompt_eval_duration"),
                "eval_duration_ns": response.get("eval_duration"),
                "estimated_active_kv_bytes_f16": (
                    (
                        int(response.get("prompt_eval_count", 0))
                        + int(response.get("eval_count", 0))
                    )
                    * int(geometry["kv_bytes_per_token_f16"])
                    if geometry is not None
                    else None
                ),
                "response": response.get("message", {}).get("content", ""),
                "samples": samples,
                "summary": summarize(samples),
                "sampling_errors": errors,
            }
        )

    if SERVER_LOG.exists():
        log_lines = SERVER_LOG.read_bytes()[server_log_start:].decode(
            "utf-8", errors="replace"
        ).splitlines()
    else:
        log_lines = []
    kv_log_evidence = [
        line
        for line in log_lines
        if any(
            phrase in line.lower()
            for phrase in (
                "kv buffer size",
                "kv self size",
                "kv_size",
                "type_k",
                "k (f16)",
                "k (bf16)",
            )
        )
    ]
    result = {
        "model": model,
        "metadata": metadata,
        "derived_kv_geometry": geometry,
        "baseline": baseline,
        "warmup": {
            "elapsed_ms": warmup_ms,
            "prompt_eval_count": warmup.get("prompt_eval_count"),
            "eval_count": warmup.get("eval_count"),
            "load_duration_ns": warmup.get("load_duration"),
            "summary": summarize(warmup_samples),
            "sampling_errors": warmup_errors,
        },
        "repetitions": repetitions,
        "steady_state_summary": summarize(
            [sample for run in repetitions for sample in run["samples"]]
        ),
        "kv_cache_log_evidence": kv_log_evidence,
        "request_latency_median_ms": sorted(
            float(run["elapsed_ms"]) for run in repetitions
        )[len(repetitions) // 2],
    }
    unload(model)
    return result


def main() -> None:
    messages = make_messages()
    tags = get_json("/api/tags").get("models", [])
    tags_by_name = {model["name"]: model for model in tags}
    available = set(tags_by_name)
    missing = [model for model in MODELS if model not in available]
    if missing:
        raise RuntimeError(f"Models must be pulled before benchmarking: {missing}")

    results = {
        "ollama_version": subprocess.check_output(
            [str(OLLAMA_BIN), "--version"], text=True
        ).strip(),
        "gpu": gpu_snapshot(),
        "context_length": NUM_CTX,
        "max_generated_tokens": NUM_PREDICT,
        "repetitions_per_model": REPETITIONS,
        "sample_interval_s": SAMPLE_INTERVAL_S,
        "prompt_characters": sum(len(message["content"]) for message in messages),
        "models": [
            run_model(model, messages, tags_by_name[model]) for model in MODELS
        ],
    }
    OUTPUT.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
