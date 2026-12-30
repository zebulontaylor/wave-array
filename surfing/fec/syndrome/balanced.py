#!/usr/bin/env python3
"""Emit a separate conventional 8×30 pipeline with local input copies and shorter XOR groups."""

from argparse import ArgumentParser
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from generate import chunk_rows, module, parity
from prove import chunks, yosys


def source(group=4, roots_per_copy=3):
    if not 2 <= group <= 8 or not 1 <= roots_per_copy <= 30:
        raise ValueError("expected 2..8 inputs per group and 1..30 roots per copy")
    rows = chunk_rows(8, range(30))
    lines = [module("fec8x30", 8, rows, False), """
module fec8x30_pipe(
    input wire clk,
    input wire [79:0] data,
    output reg [299:0] result
);"""]
    for i in range((30+roots_per_copy-1)//roots_per_copy):
        lines += [f"""    `ifdef SKY130_FOLD
    wire [79:0] bank{i};
    for (genvar j=0; j<80; j=j+1) begin : inputs{i}
        sky130_fd_sc_hd__dfxtp_1 launch(.CLK(clk), .D(data[j]), .Q(bank{i}[j]));
    end
    `else
    reg [79:0] bank{i};
    always @(posedge clk) bank{i} <= data;
    `endif"""]
    mid, outputs = [], []
    for bit, row in enumerate(rows):
        bank = f"bank{bit//(10*roots_per_copy)}"
        start = len(mid)
        mid.extend(parity(bank, row[i:i+group]) for i in range(0, len(row), group))
        outputs.append(parity("mid", range(start, len(mid))))
    lines.append(f"    reg [{len(mid)-1}:0] mid;")
    lines.append("    always @(posedge clk) begin")
    for dest, expressions in (("mid", mid), ("result", outputs)):
        lines.extend(f"        {dest}[{i}] <= {expr};" for i, expr in enumerate(expressions))
    lines.extend(["    end", "endmodule", ""])
    return "\n".join(lines)


def proof(path):
    with TemporaryDirectory() as directory:
        cell = Path(directory) / "dfxtp.sv"
        cell.write_text("""module sky130_fd_sc_hd__dfxtp_1(input wire CLK,D, output reg Q);
    always @(posedge CLK) Q <= D;
endmodule
""")
        out = Path(directory) / "balanced.json"
        for mode in ("", "-DSKY130_FOLD"):
            yosys(f'read_verilog -sv {mode} "{cell}" "{path}"; proc; flatten; opt_clean; '
                  f'check -assert; write_json "{out}"')
            chunks(json.loads(out.read_text())["modules"], "fec8x30", 8, range(30))


if __name__ == "__main__":
    ap = ArgumentParser(description=__doc__)
    ap.add_argument("--group", type=int, default=4)
    ap.add_argument("--roots-per-copy", type=int, default=3)
    ap.add_argument("--out", type=Path, default=Path("build/fec/balanced"))
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--prove", action="store_true")
    args = ap.parse_args()
    rtl = source(args.group, args.roots_per_copy)
    dest = args.out / "fec8x30.sv"
    if args.check:
        if not dest.exists() or dest.read_text() != rtl:
            raise SystemExit(f"stale or missing {dest}")
    else:
        args.out.mkdir(parents=True, exist_ok=True)
        dest.write_text(rtl)
    print("Checked" if args.check else "Wrote", dest)
    if args.prove:
        proof(dest)
