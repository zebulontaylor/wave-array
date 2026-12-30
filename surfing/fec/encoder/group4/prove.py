#!/usr/bin/env python3
"""Reconstruct the 32-symbol lookahead maps from RTL and prove their parity."""

from functools import reduce
import json
from operator import xor
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from encoder.group4.generate import source
from encoder.prove import coefficients, encode_basis, read_maps
from encoder.generate import maps


def apply(rows, data):
    return [reduce(xor, (data[b] for b in row), 0) for row in rows]


def support(text, pipeline):
    with TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "group4.sv").write_text(text)
        subprocess.run(["yosys", "-qp", "read_verilog -sv group4.sv; "
                        f"chparam -set PIPELINED {int(pipeline)} fec_group4_region; "
                        "proc; opt_clean; write_json group4.json"], cwd=root, check=True)
        modules = json.loads((root / "group4.json").read_text())["modules"]
    columns = [1 << b for b in range(320)]
    for name, depth in (("expand", 0), ("region", 3 if pipeline else 2), ("finish", 0)):
        columns = apply(coefficients(modules["fec_group4_" + name], depth), columns)
    return [[b for b in range(320) if row >> b & 1] for row in columns]


def main():
    text = source()
    rows = support(text, True)
    if rows != support(text, False):
        raise ValueError("grouped maps disagree")
    baseline = encode_basis(read_maps(maps()))
    dividend = [0] * 300 + baseline[:5140]
    remainder = [0] * 300
    for offset in range(0, 5440, 320):
        data = dividend[offset:offset+320]
        combined = [a ^ b for a, b in zip(data, remainder + [0] * 20, strict=True)]
        remainder = apply(rows, combined)
    if remainder != baseline[5140:]:
        raise ValueError("grouped remainder disagrees with four taps")
    print("PASS 17 updates of 32 symbols, both maps and all 5140 payload columns agree")


if __name__ == "__main__":
    main()
