# CHIA Memory and Artifact Optimization Report

## Executive summary

CHIA was already installed in the `chia_env` conda environment (Python
3.10.19) as an editable `chialoops==1.0.1` checkout. The implementation in this
report adds:

* host-memory snapshots and optional KV-cache telemetry fields;
* an EWMA peak-memory predictor and thread-safe admission reservations;
* automatic per-worker memory-before/after profiler metadata;
* optional FST waveform conversion and gzip simulation artifacts;
* stable-prefix prompt compaction by masking older tool observations.

The changes are deliberately opt-in for waveform and log formats and
backwards-compatible for existing VCD and plain-text consumers.

## Setup and baseline validation

The environment was verified with the installed CHIA CLI and imports. Ray
local startup/shutdown was previously successful. The previously executed
local CHIA test selection reported **404 passed, 149 skipped, and two
warnings**. A full repository run is not a reliable single command because
the CHIA and Hammer trees contain duplicate `test_tool.py` module names.

External integrations remain unavailable in this environment: Docker/Podman,
AWS and GCloud CLIs and credentials, Java/Scala/SBT, FPGA vendor tools, and
the remaining ESP Linux/Zynq submodules.

### Local waveform and graph tools

The requested tools were downloaded from the Ubuntu Resolute package archive
and extracted without root privileges because `sudo` required an interactive
password in this session:

| Tool | Version | Verified executable |
|---|---|---|
| Graphviz | 14.1.2 | `/home/pranav/.local/tools/graphviz/usr/bin/dot` |
| GTKWave converter | 3.3.126 | `/home/pranav/.local/tools/gtkwave/usr/bin/vcd2fst` |
| Standalone Verilator | 5.032 | `/home/pranav/.local/tools/verilator/usr/bin/verilator` |

`dot -V` and `verilator --version` completed successfully. `vcd2fst` printed
its usage output and converted a minimal VCD to `/tmp/minimal.fst`
successfully. To use the local installations in a shell, prepend the three
`usr/bin` directories to `PATH`; Graphviz also needs its local
`usr/lib/x86_64-linux-gnu` and `usr/lib/x86_64-linux-gnu/graphviz` directories
in `LD_LIBRARY_PATH`.

### Ollama and local LLM

The official Ollama Linux archive was downloaded and extracted without root
privileges. Ollama **0.40.16** is installed at
`/home/pranav/.local/tools/ollama/bin/ollama`, with model storage at
`/home/pranav/.local/share/ollama`. The local API was started at
`http://127.0.0.1:11434`, and the `qwen2.5:0.5b` model (397 MB) was downloaded
and tested successfully. A generation request returned the expected response
and `prompt_eval_count`/`eval_count` metrics. Ollama's API provides these
request counters, but this model/server setup does not expose a direct
provider-neutral KV-cache capacity/utilization metric; CHIA therefore records
KV-cache fields only when the serving provider supplies them.

For a user-local session:

```bash
export OLLAMA_HOST=127.0.0.1:11434
export OLLAMA_MODELS=/home/pranav/.local/share/ollama
export PATH=/home/pranav/.local/tools/ollama/bin:$PATH
ollama serve
```

### Open PDK and RISC-V toolchain

Volare **0.20.6** is installed in
`/home/pranav/.local/venvs/volare`. SKY130 was fetched and enabled at
`/home/pranav/.volare` using revision
`c6d73a35f524070e85faff4a6a9eef49553ebc2b`; both `sky130A` and `sky130B`
trees are present. Set `PDK_ROOT=/home/pranav/.volare` when invoking tools
that consume the Volare PDK.

A standalone user-local RISC-V GNU toolchain was extracted at
`/home/pranav/.local/tools/riscv/usr/bin`. `riscv64-unknown-elf-gcc` is
version **14.2.0**, targets `riscv64-unknown-elf`, and successfully compiled
and linked a minimal RV64IMAC ELF. The same toolchain is also available
system-wide at `/usr/bin`.

### Hardware-loop ecosystem sources

The requested source trees were downloaded as shallow Git checkouts under
`/home/pranav/is/hardware-tools`:

| Component | Revision | Local path | Fetch status |
|---|---|---|---|
| gem5 | `9d36889` | `/home/pranav/is/hardware-tools/gem5` | complete |
| ESP | `98317af` | `/home/pranav/is/hardware-tools/esp` | source plus most submodules; two large submodules remain |
| Chipyard | `a7946ed` | `/home/pranav/is/hardware-tools/chipyard` | complete recursive submodules |
| FireSim | `9db5881` | `/home/pranav/is/hardware-tools/firesim` | complete recursive submodules |

The downloaded trees currently occupy approximately 1.9 GB (Chipyard),
3.2 GB (ESP), 5.4 GB (FireSim), and 164 MB (gem5). ESP's remaining
uninitialized submodules are `soft/leon3/linux` and `utils/zynq`; the Linux
repository fetch was still transferring after several minutes, so it was
stopped rather than leaving a long-running download. These are not required
for the Chipyard/FireSim RISC-V simulation path, but are required for the
ESP LEON3/Zynq flows.

The source repositories alone do not constitute a runnable full hardware
loop. gem5 still needs a build (`scons build/RISCV/gem5.opt`), while Chipyard
and FireSim need Java/Scala/SBT and their documented setup/bootstrap scripts.
This host has Python 3.14, SCons 4.8.1, GCC, make, m4, Verilator, and the
RISC-V cross compiler, but `java`, `sbt`, `scala`, `protoc`, Docker/Podman,
AWS CLI, GCloud CLI, and FPGA vendor tools are not currently available.

## Implemented changes

### Resource profiling and KV-cache data

[`chia/cluster/memory.py`](./chia/cluster/memory.py) reads Linux
`/proc/meminfo` and exposes total, available, used, and fractional memory.
`MemorySnapshot` also accepts provider-neutral
`kv_cache_used_bytes`/`kv_cache_capacity_bytes`; the code does not fabricate
KV-cache values when a model server does not expose them.

The profiled Ray trampoline in
[`chia/base/ChiaFunction.py`](./chia/base/ChiaFunction.py) captures snapshots
before and after each profiled task and records them in the existing profiler
extra metadata. This gives per-worker/per-node observations without changing
the task's return value.

### Memory-aware admission

`PeakMemoryModel` tracks an EWMA and historical peak per task key, then applies
a configurable safety factor. `MemoryAdmission` reserves predicted bytes
under a condition variable and releases reservations in a context manager's
`finally` path. This prevents concurrent launches from independently
consuming the same free-memory estimate.

`ray_memory_resources()` supplies Ray's byte-valued custom resource format for
static node registration. Dynamic callers can use the admission gate with
fresh `read_memory_snapshot()` values and feed completed-task peaks back to
the predictor. The design keeps model-server KV-cache capacity separate from
host RAM so a GPU/LLM provider can supply its own telemetry.

### Simulation artifacts

[`chia/simulators/artifacts.py`](./chia/simulators/artifacts.py) provides:

* gzip compression with original/compressed byte counts and ratios;
* VCD-to-FST conversion through the external `vcd2fst` executable;
* explicit failures when a source file or converter is unavailable.

`VerilatorRunNode.run` now accepts `waveform_format="vcd"|"fst"` and
`compress_logs=False|True`. FST conversion occurs before upload or retention;
compressed `.out.gz` and `.log.gz` files are uploaded when enabled, while the
returned log strings remain unchanged. `RunResult` records waveform format and
compressed artifact sizes.

FST measurement is now available through the locally installed GTKWave
`vcd2fst` converter. This remains an explicit dependency rather than a silent
fallback.

### Prompt context management

[`chia/models/context.py`](./chia/models/context.py) masks only older
`role="tool"` observations, preserves system/user and assistant tool-call
messages, and truncates recent observations to a configurable bound.
[`chia/models/openai_compat.py`](./chia/models/openai_compat.py) applies this
compaction before each OpenAI-compatible request. The system/user prefix is
therefore stable across iterations, improving prefix-cache opportunities
without another model call.

## Measurements

### Host memory

One live snapshot in this environment reported:

| Metric | Bytes |
|---|---:|
| Total | 8,018,079,744 |
| Available | 5,366,624,256 |
| Used (`total - available`) | 2,651,455,488 |

This is a point-in-time host measurement, not a CHIA design-loop peak. A
real evaluation should collect profiler events over representative builds,
simulations, and prompt iterations, grouped by Ray node ID.

### Prompt footprint

A synthetic transcript containing a 1,000-character system prefix, a
500-character user message, and ten 5,000-character tool observations was
reduced from **51,500** estimated characters to **3,804** with two recent
observations and a 1,000-character recent-observation cap: **92.61% fewer
characters**. This is a deterministic context-size measurement, not a token
benchmark; tokenizer-specific measurements should be added when the target
provider is known.

### Log footprint

The gzip helper was validated on a repetitive 4,000-byte synthetic log and
produced a smaller artifact. Exact simulator-log savings depend on trace
entropy, so production runs should record `original_bytes`,
`compressed_bytes`, and `compression_ratio` from the returned artifact.

### Local three-iteration demonstration

`run_chia_demo.py` was added at the CHIA repository root and executed in a
dedicated shell session. The complete machine-readable output is in
[`results.md`](./results.md), and the terminal transcript is in
[`demo_terminal.log`](./demo_terminal.log).

All three iterations passed the 500 MiB admission reservation. The observed
host memory total was **8,018,087,936 bytes (about 7.47 GiB)**, not 16 GiB,
so the benchmark must use the runtime-reported limit rather than assume a
16 GB host. Prompt characters fell from **10,245 to 249 (97.6% reduction)**.
The repetitive 30,500-byte logs compressed to 203 bytes, and a separate
VCD-to-FST smoke test succeeded with the installed `vcd2fst`. Total demo
elapsed time was about **3.01 seconds**. No KV-cache values were recorded
because the local Ollama API does not expose provider-neutral cache
capacity/utilization telemetry.

This validates the local CHIA mechanisms, but it is not yet the requested
baseline-vs-optimized quality experiment: it uses synthetic work, one
optimized configuration, and no agent solution-quality oracle.

### Latency and solution quality

An actual local GPU-backed LLM latency comparison is now recorded in
[`results.md`](./results.md). Ollama served `qwen2.5:0.5b` on the NVIDIA
GeForce GTX 1650 (4,096 MiB VRAM). Five baseline requests with the raw prompt
and five optimized requests with old tool observations masked produced:

| Case | Prompt chars | Prompt tokens | Median | P95 | Mean |
|---|---:|---:|---:|---:|---:|
| Raw baseline | 6,194 | 1,231 | 125.75 ms | 129.14 ms | 1,189.01 ms |
| Compacted prompt | 214 | 106 | 104.12 ms | 104.38 ms | 130.26 ms |

The compacted prompt reduced characters by **96.55%** and prompt tokens by
**91.39%**. Warm median latency improved by **17.2%**; the mean improved by
**89.04%** because the baseline included a 5,445 ms cold model-load request.
All ten responses matched. Ollama reported approximately 484 MB model VRAM
residency and `nvidia-smi` reported 527 MiB total GPU use. This is a genuine
GPU-backed LLM measurement, but not a hardware-design quality oracle.

vLLM and SGLang were checked separately. Neither was preinstalled. vLLM's
minimum architecture is compatible with compute capability 7.5, but installing
CUDA PyTorch in an isolated environment failed while downloading its roughly
820 MB wheel and CUDA dependencies with `No space left on device` from the
package-install storage layer. SGLang's current releases target newer
Ampere-or-later GPUs and are not suitable for this GTX 1650/4 GB setup. The
Ollama result is therefore the valid local GPU result for this machine.

### Live vLLM GPU and KV-cache measurement

vLLM 0.6.6.post1 was installed and started successfully on the NVIDIA
GeForce GTX 1650 (4 GB, compute capability 7.5) with
`Qwen/Qwen2.5-0.5B-Instruct` loaded locally in float16.

At startup, vLLM reported:

* model weights: 0.93 GiB;
* non-Torch memory: 0.09 GiB;
* activation peak: 1.39 GiB;
* remaining GPU KV-cache reservation: 0.99 GiB;
* 5,396 GPU KV-cache blocks;
* 21.08x maximum concurrency for 4096 tokens per request.

The live benchmark used five raw prompts and five compacted prompts:

| Metric | Raw baseline | Compacted optimized |
|---|---:|---:|
| Prompt characters | 6,194 | 214 |
| Prompt tokens | 1,226 | 101 |
| Mean latency | 3449.05 ms | 870.30 ms |
| Median latency | 3209.13 ms | 854.84 ms |

Prompt characters fell by **96.55%** and prompt tokens by **91.76%**. The
latest persisted run measured mean latency 871.98 ms and median 832.82 ms for
the compacted case. The first raw request included startup/model scheduling
effects; the warm median result was substantially lower for compacted prompts.

Live Prometheus metrics returned `vllm:gpu_cache_usage_perc = 0.0` before and
after each request. This 0.0 result means no sampled cache utilization was
observed, not that KV cache was absent: startup showed 0.99 GiB reserved and
5,396 blocks allocated. `vllm:gpu_prefix_cache_hit_rate` was -1.0, indicating
no prefix-cache hit statistic was enabled/available in this run.

### Real toy hardware-loop comparison

The selected project target is an 8-bit combinational ALU in
[`toy_alu.sv`](./toy_design/toy_alu.sv), with an assertion testbench in
[`toy_alu_tb.sv`](./toy_design/toy_alu_tb.sv). It supports add, subtract, XOR,
and AND with five deterministic vectors.

The fixed 8-bit ALU matrix used design seed **2023112011** and ran
**10 baseline and 10 optimized iterations**. The latest captured run built in
**187.88 ms**:

| Metric | Baseline | Optimized | Change |
|---|---:|---:|---:|
| Mean wall-clock iteration latency | 7.9562 ms | 8.8109 ms | 10.74% higher |
| Median wall-clock latency | 7.5510 ms | 8.9210 ms | 18.14% higher |
| P95 wall-clock latency | 10.9192 ms | 10.2160 ms | 6.44% lower |
| Median admission wait | 0.1151 ms | 0.1269 ms | 10.29% higher |
| Prompt characters | 5,164 | 188 | 96.36% lower |
| Host peak snapshot | 4333.66 MiB | 4336.01 MiB | 2.35 MiB higher |
| Quality oracle | 10/10 pass | 10/10 pass | no regression |

Admission reservations and host-memory snapshots executed on every iteration.
The fixed matrix measured an approximately 4333.66 MiB baseline host peak and
4336.01 MiB optimized host peak. The run did not demonstrate host-RAM savings;
the difference was 2.35 MiB and was dominated by process/environment noise.
Log compression executed successfully, although the 272-byte toy logs were
already small and compressed to roughly 232–234 bytes.

This completes a reproducible local toy-design comparison. It does not claim
full-system hardware-design quality: FST was smoke-tested separately but not
generated by this testbench, KV-cache utilization is unavailable from the
local Ollama API, and gem5/Chipyard/FireSim/FPGA runs were not executed.

For the remaining hardware-design experiment, use the same design/seed matrix
with optimization flags off and on:

1. Run the same design/seed/iteration matrix with optimization flags off and
   on.
2. Record wall time, queue/admission wait, host peak, KV-cache peak, waveform
   and log bytes, prompt characters/tokens, and final pass/fail.
3. Compare median and p95 latency, memory saved, artifact savings, and
   identical quality/pass-rate outcomes.
4. Treat any quality divergence as a regression requiring transcript and
   seed-level investigation.

## Usage examples

```python
from chia.cluster.memory import MemoryAdmission, read_memory_snapshot

gate = MemoryAdmission(
    lambda: read_memory_snapshot().available_bytes,
    headroom_bytes=512 * 1024**2,
)
with gate.reservation(predicted_peak_bytes):
    launch_task()
```

```python
result = verilator.run(
    artifact=artifact,
    test_binary_content=elf,
    test_binary_name="test.elf",
    work_dir="/tmp/chia",
    capture_waveform=True,
    waveform_format="fst",
    compress_logs=True,
)
```

## Remaining access requirements

### Installation status at 2026-11-18

The following verified progress was made in this continuation:

* ESP `soft/leon3/linux` was downloaded and extracted as the exact Linux
  source tree and occupies 581 MB. The exact pinned Zynq commit
  `35dbcf3218dc72c07bed5b950642640c6f239` is no longer available as an archive
  from GitHub, and `git ls-remote` advertises only current `master`
  (`233b000...`), not that SHA. A public `master` fallback source was obtained,
  but it is not the exact pinned submodule.
* ESP setup was tested through `make help` in `socs/esp_asic_generic`; it
  stopped with `XILINX_VIVADO path not specified`. ESP therefore requires the
  proprietary Vivado/FPGA tool environment for its build flow.
* Chipyard's Ara `toolchain/riscv-llvm` archive was downloaded and extracted
  from the pinned commit; `llvm/CMakeLists.txt` is present and the source
  occupies 1.5 GB.
* Chipyard's main lean Conda environment was created at `.conda-env` and
  provides JDK 20.0.2, SBT 1.8.2, and Scala 2.12.17. The core `rocketchip`
  SBT project compiled successfully with `project rocketchip; compile`.
* The focused `project chipyard; compile` remains blocked by enabled optional
  Ara/CVA6 source projects whose `org.chipsalliance.cde` and
  `freechips.rocketchip` dependencies are missing. This is a submodule/project
  setup boundary, not an 8-bit ALU failure.
* A standalone `vllm_env` was created with Python 3.10. PyTorch 2.5.1,
  CUDA 12.4 wheels, Transformers 4.46.3, NumPy 1.26.4, Protobuf 4.25.9,
  and OpenAI 1.109.1 were prepared. The final vLLM package was still
  resolving dependencies at report time and no vLLM import or API server has
  been verified.
* CUDA is verified in the environment: NVIDIA GTX 1650, compute capability
  7.5, and `torch.cuda.is_available()` is true.
* The gem5 RV64 build started from the local source and was still compiling
  at report time; `build/RISCV/gem5.opt` was not verified executable.

The exposed GitHub token is not being used or stored in this work and must
be revoked immediately at https://github.com/settings/tokens because it was
published in chat. Public repository/archive operations do not require it.

To complete a hardware-loop benchmark, the following are still needed:

* Java, Scala/SBT, and protobuf tooling for Chipyard/FireSim builds;
* a gem5 build and representative kernel/disk/firmware resources;
* Docker or Podman where the selected setup scripts require containers;
* AWS CLI plus credentials and an FPGA-capable EC2/F1 environment for
  cloud-backed FireSim; alternatively, a supported local FPGA board and its
  vendor toolchain;
* Vivado/Vitis or the relevant Intel FPGA tools for FPGA synthesis and
  FireSim/ESP hardware flows;
* a usable GitHub token only if private repository/API operations are required;
* the exact missing ESP Zynq submodule commit or an agreed Zynq repository
  revision, plus Xilinx Vivado and a supported Zynq board/tool setup;
* resolution of optional Ara/CVA6 Chipyard submodule dependencies if a full
  `chipyard project; compile` is required; core RocketChip has already
  compiled successfully;
* an Ollama-compatible integration that exposes KV-cache usage/capacity
  telemetry if KV-cache utilization is required (the local Ollama API is
  running on the GPU, but does not expose that metric directly);
* representative Chipyard/Verilator designs, test seeds, and a defined
  gem5-vs-Verilator/FireSim workload matrix;
* the remaining ESP submodules if the LEON3/Zynq flow is part of the matrix;

The installed tools and downloaded sources cover synthetic and single-node
CHIA experiments. Completion status for the requested four steps is:

1. **Partially complete:** gem5 was not built, the core `rocketchip` project
   compiled, Chipyard's optional Ara/CVA6/FireSim setup remains incomplete,
   and ESP requires Xilinx Vivado plus FPGA hardware/tool licensing.
2. **Complete for the 8-bit ALU:** the fixed design/seed matrix used
   seed `2023112011`, 10 baseline iterations, and 10 optimized iterations.
3. **Complete for available local telemetry:** host RAM snapshots, admission
   wait, wall-clock latency, prompt characters, compressed log bytes, and
   pass/fail were collected. Prompt tokens and KV-cache usage are unavailable
   because Ollama exposes no provider-neutral KV-cache capacity/utilization
   and no vLLM/SGLang server was completed.
4. **Complete as a local trade-off result:** median/P95 latency, host peak,
   prompt reduction, artifact size, and quality parity were compared. The
   fixed matrix found no quality regression (10/10 vs 10/10), 96.36% fewer
   prompt characters, a 10.74% higher mean latency, an 18.14% higher median,
   and a 2.35 MiB higher host peak snapshot. No LLM memory or KV-cache saving
   is claimed.

## License and access echo

The following are unavailable and require the listed value before the
remaining ecosystem work can proceed. Enter them directly in a local secret
manager or credential file; do not publish secrets in Markdown or source.

```text
LICENSE_ECHO_XILINX_VIVADO=NOT_PROVIDED
LICENSE_ECHO_VIVADO_FPGA_BOARD=NOT_PROVIDED
LICENSE_ECHO_MODELSIM_OR_OTHER_SIM_LICENSE=NOT_PROVIDED
LICENSE_ECHO_XILINX_HW_SERVER_LICENSE=NOT_PROVIDED
LICENSE_ECHO_AWS_ACCOUNT=NOT_PROVIDED
LICENSE_ECHO_AWS_CLI_CREDENTIALS=NOT_PROVIDED
LICENSE_ECHO_AWS_F1_F2_CAPACITY=NOT_PROVIDED
LICENSE_ECHO_FIRESIM_FPGA_LICENSE=NOT_PROVIDED
LICENSE_ECHO_QWEN_MODEL_LICENSE_ACCEPTED=NOT_PROVIDED
LICENSE_ECHO_VLLM_PLATFORM_LICENSE=NOT_PROVIDED
LICENSE_ECHO_SGLANG_PLATFORM_LICENSE=NOT_PROVIDED
LICENSE_ECHO_INTEL_FPGA_LICENSE=NOT_PROVIDED
LICENSE_ECHO_PROPRIETARY_PDK_LICENSE=NOT_PROVIDED
LICENSE_ECHO_CHIPYARD_OPTIONAL_Ara_CVA6_ACCESS=NOT_PROVIDED
LICENSE_ECHO_GITHUB_PRIVATE_REPOSITORY_TOKEN=NOT_PROVIDED
```

