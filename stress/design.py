"""A synthetic Verilog design whose simulation memory we can choose.

Verilator keeps arrays inside the simulator's C++ model, so a design with a
large memory array makes the compiled simulator hold that many bytes in RAM
while it runs. That is the same kind of footprint a real design with large
caches or memories produces, and it lets a stress test pick an exact size
without needing a huge design or a very long build. A small amount of random
logic (N copies of a block) is kept so the build is not trivial.

The build itself uses a roughly fixed amount of memory (Verilator plus g++),
so the peak of one build-and-run job is about max(build, MEM_MIB). Run
calibrate.py to see the real numbers on your machine.
"""
from __future__ import annotations

from pathlib import Path

_BLOCK = """\
module blk #(parameter int SEED = 1) (
    input  logic        clk,
    input  logic [63:0] a,
    input  logic [63:0] b,
    output logic [63:0] y
);
  logic [63:0] r [0:63];
  logic [5:0]  idx = 6'd0;
  always_ff @(posedge clk) begin
    idx    <= idx + 6'd1;
    r[idx] <= (a * b) ^ (r[idx - 6'd1] + 64'(SEED)) ^ {r[idx][31:0], r[idx][63:32]};
    y      <= r[idx] + a;
  end
endmodule
"""

_TOP = """\
module top (
    input  logic        clk,
    output logic [63:0] out
);
  localparam int DEPTH = __DEPTH__;
  logic [63:0] mem [0:DEPTH-1];
  logic [63:0] cnt = 64'd1;
  logic [63:0] mem_q;
  always_ff @(posedge clk) begin
    mem[cnt[31:0] % DEPTH] <= cnt;
    mem_q <= mem[(cnt[31:0] >> 3) % DEPTH];
  end
  logic [63:0] ys [0:__N__-1];
  always_ff @(posedge clk) cnt <= cnt * 64'd6364136223846793005 + 64'd1442695040888963407;
  genvar i;
  generate
    for (i = 0; i < __N__; i++) begin : g
      blk #(.SEED(i + 1)) u (.clk(clk), .a(cnt ^ 64'(i)), .b(cnt + 64'(i)), .y(ys[i]));
    end
  endgenerate
  always_comb begin
    out = mem_q;
    for (int k = 0; k < __N__; k++) out = out ^ ys[k];
  end
endmodule
"""

_TB = """\
module tb;
  logic clk = 1'b0;
  logic [63:0] out;
  top dut (.clk(clk), .out(out));
  always #5 clk = ~clk;
  initial begin
    #2000;
    $display("done out=%h", out);
    $finish;
  end
endmodule
"""


def write_design(workdir: Path, mem_mib: int, n: int = 4) -> list[Path]:
    """Write the design into workdir and return the files.

    mem_mib is the size of the simulated memory array in MiB (64-bit words).
    n is the number of small logic blocks.
    """
    if n < 1 or mem_mib < 1:
        raise ValueError("n and mem_mib must be at least 1")
    depth = mem_mib * 2**20 // 8
    workdir.mkdir(parents=True, exist_ok=True)
    top = _TOP.replace("__N__", str(n)).replace("__DEPTH__", str(depth))
    files = []
    for name, text in (("blk.sv", _BLOCK), ("top.sv", top), ("tb.sv", _TB)):
        path = workdir / name
        path.write_text(text, encoding="utf-8")
        files.append(path)
    return files


def build_cmd(workdir: Path, files: list[Path], *, make_jobs: int = 2) -> list[str]:
    """The Verilator command line. make_jobs bounds the parallel g++ processes."""
    return [
        "verilator", "--binary", "--timing",
        "-Wno-fatal", "-Wno-lint", "-Wno-style",
        "--top-module", "tb",
        "--Mdir", str(workdir / "obj_dir"),
        "-j", str(make_jobs),
        *[str(f) for f in files],
    ]


def run_cmd(workdir: Path) -> list[str]:
    """Command that runs the simulator built by build_cmd."""
    return [str(workdir / "obj_dir" / "Vtb")]
