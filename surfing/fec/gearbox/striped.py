"""Emit the constant GF(1024) maps for four parallel eight-symbol stripes."""

from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from syndrome.generate import parity, rows


def transform(name, width, powers):
    """The i-th 10-bit output is input[i % width] times alpha**powers[i]."""
    lines = [f"module fec_{name}(input wire [{10*width-1}:0] data,",
             f"                   output wire [{10*len(powers)-1}:0] result);"]
    for i, power in enumerate(powers):
        for bit, support in enumerate(rows([power])):
            terms = [10*(i % width)+j for j in support]
            lines.append(f"    assign result[{10*i+bit}] = {parity('data', terms)};")
    return "\n".join([*lines, "endmodule", ""])


def maps():
    # Stripe s starts eight positions after stripe s-1. All four advance
    # by 32 symbols between rows, including the two syndrome accumulators.
    return "\n".join([
        transform("syn_stride", 30, [32*j for j in range(30)]),
        transform("syn_weight", 120, [8*(3-s)*j for s in range(4) for j in range(30)]),
        transform("eval_start", 31, [(8*s-543)*(j % 16) for s in range(4) for j in range(31)]),
        transform("eval_stride", 31, [32*(j % 16) for j in range(31)]),
    ])


def generate(check=False):
    path = HERE.parents[2] / "build/fec/striped/fec_stripe_maps.sv"
    body = maps()
    if check:
        if not path.exists() or path.read_text() != body:
            raise ValueError(f"stale or missing {path}")
    else:
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(body)


if __name__ == "__main__":
    import vectors
    vectors.main(striped_maps=generate)
