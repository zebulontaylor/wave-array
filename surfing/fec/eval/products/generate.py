#!/usr/bin/env python3
"""Regroup the decoder's Forney field products between single launch and capture banks."""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from eval.generate import linear, polynomial

STEPS = {"pow3": [2], "pow5": [4], "pow17": [16], "pow15": [2, 4], "mul2": [2]}


def stage(name, power):
    # Use the exact product and polynomial reduction emitted by the decoder.
    products = polynomial().replace("        product", "    assign product").replace(" <= ", " = ")
    return f"""module {name}(
    input wire [9:0] lhs, b,
    output wire [9:0] reduced
);
    wire [9:0] a;
    wire [18:0] product;
{linear("a", "lhs", 10, power)}
{products}
{linear("reduced", "product", 19)}
endmodule

"""


def source(kind):
    top = f"fec_{kind}"
    size = 20 if kind == "mul2" else 10
    body = ""
    terms = ["data_q[9:0]"]
    connections = []
    for i, power in enumerate(STEPS[kind]):
        name = f"{top}_stage{i}"
        body += stage(name, power)
        rhs = "data_q[19:10]" if kind == "mul2" else terms[-1]
        connections += [f"    wire [9:0] q{i};",
                        f"    {name} m{i}(.lhs({terms[-1]}), .b({rhs}), .reduced(q{i}));"]
        terms.append(f"q{i}")
    return body + f"""module {top}_wave(
    input wire clk,
    input wire [{size-1}:0] data,
    output reg [9:0] result
);
    reg [{size-1}:0] data_q;
{chr(10).join(connections)}
    always @(posedge clk) begin
        data_q <= data;
        result <= {terms[-1]};
    end
endmodule
"""


def generate(out, check=False):
    if not check:
        out.mkdir(parents=True, exist_ok=True)
    for kind in STEPS:
        path = out / f"fec_{kind}.sv"
        if check:
            if not path.exists() or path.read_text() != source(kind):
                raise SystemExit(f"missing or stale {path}")
        else:
            path.write_text(source(kind))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("build/fec/products"))
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    generate(args.out, args.check)
    print("Checked" if args.check else "Wrote", *STEPS, "in", args.out)
