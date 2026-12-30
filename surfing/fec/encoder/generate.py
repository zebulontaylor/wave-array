#!/usr/bin/env python3
"""Expand the RS(544,514) remainder step into fixed binary XOR maps."""

import argparse
from pathlib import Path
import sys

FEC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FEC))
from reference.rs544 import GENERATOR, M, NSYM, mul
from syndrome.generate import module, parity

BUILD = FEC.parents[1] / "build/fec/encoder"
MAPS = "fec_tx_maps.sv"


def supports(width=8):
    """Columns of f(z) z^30 mod g(z), with the first input symbol at bit zero."""
    if not 1 <= width < NSYM:
        raise ValueError(f"width must be in 1..{NSYM - 1}")
    rows = [[] for _ in range(M * NSYM)]
    for source in range(M * width):
        symbol, bit = divmod(source, M)
        # Start with the remainder of a single symbol, then shift it past
        # the symbols that follow it. Characteristic two makes subtraction XOR.
        rem = [mul(1 << bit, coef) for coef in GENERATOR[1:]]
        for _ in range(width - symbol - 1):
            rem = [x ^ mul(rem[0], coef)
                   for x, coef in zip(rem[1:] + [0], GENERATOR[1:])]
        for i, value in enumerate(rem):
            for j in range(M):
                if value >> j & 1:
                    rows[M * i + j].append(source)
    return rows


def maps(width=8):
    """Split after the first two taps. Both tail variants implement the same rows."""
    if not 1 <= width < NSYM // 2:
        raise ValueError("two complete taps and a nonempty tail are required")
    rows = supports(width)
    head = 2 * width * M
    lines = [
        f"// {width} input symbols, earliest symbol in data[9:0].",
        f"module fec_tx_head(input wire [{width*M-1}:0] data,",
        f"                   output wire [{head-1}:0] result);",
    ]
    for bit, row in enumerate(rows[:head]):
        lines.append(f"    assign result[{bit}] = {parity('data', row)};")
    lines.append("endmodule\n")
    for pipelined in (False, True):
        lines.append(module("fec_tx_tail", width, rows[head:], pipelined))
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=BUILD)
    parser.add_argument("--symbols", type=int, default=8,
                        help="symbols in a map launch (the stream uses 8)")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        source = maps(args.symbols)
    except ValueError as error:
        parser.error(str(error))
    path = args.out / MAPS
    if args.check:
        if not path.exists() or path.read_text() != source:
            raise SystemExit(f"stale or missing {path}")
    else:
        args.out.mkdir(parents=True, exist_ok=True)
        path.write_text(source)
    print("Checked" if args.check else "Wrote", path)


if __name__ == "__main__":
    main()
