#!/usr/bin/env python3
"""Prove the dot products by expanding the Yosys RTL into weighted bit products."""

from collections import Counter
from graphlib import TopologicalSorter
import json
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def elaborate(top):
    with tempfile.TemporaryDirectory() as scratch:
        netlist = Path(scratch) / "rtl.json"
        script = f"""
read_verilog -sv rtl/dot4compact.sv rtl/tiledcompact.sv
prep -top {top} -flatten
check -assert
write_json "{netlist}"
"""
        subprocess.run(["yosys", "-q", "-e", ".*", "-p", script], cwd=ROOT, check=True)
        return json.loads(netlist.read_text())["modules"][top]


def prove(module, tile):
    """Compare coefficients of a[i]*b[j] for all lanes, rows and columns."""
    size = 2 if tile else 1
    lhs, rhs, result = ("rows", "cols", "sums") if tile else ("a", "b", "sum")
    ports = module["ports"]
    widths = {"clk": 1, lhs: 16 * size, rhs: 16 * size, result: 10 * size**2}
    for name, width in widths.items():
        p = ports[name]
        if (len(p["bits"]) != width or p.get("offset", 0) or p.get("upto", 0)
                or p["direction"] != ("output" if name == result else "input")):
            raise ValueError(f"wrong width, indexing or direction on {name}")
    a, b, out = (ports[name]["bits"] for name in (lhs, rhs, result))
    inputs = set(a + b)
    launched, captured, products, adds = {}, {}, {}, {}
    for name, cell in module["cells"].items():
        kind = cell["type"]
        if kind == "$scopeinfo":
            continue
        pins = cell["connections"]
        params = cell["parameters"]
        if kind == "$dff":
            if pins["CLK"] != ports["clk"]["bits"] or int(params["CLK_POLARITY"], 2) != 1:
                raise ValueError(f"wrong clock at {name}")
            for d, q in zip(pins["D"], pins["Q"], strict=True):
                if d in inputs:
                    launched[q] = d
                elif q in out:
                    captured[q] = d
                else:
                    raise ValueError(f"unexpected register at {name}")
        elif kind == "$and":
            x, = pins["A"]
            y, = pins["B"]
            bit, = pins["Y"]
            products[bit] = x, y
        elif kind == "$add" and not any(int(params[p], 2) for p in ("A_SIGNED", "B_SIGNED")):
            adds[tuple(pins["Y"])] = tuple(pins["A"]), tuple(pins["B"])
        else:
            raise ValueError(f"unexpected {kind} at {name}")
    if set(launched.values()) != inputs or set(captured) != set(out):
        raise ValueError("missing launch or capture registers")

    # Bound every partial sum before replacing additions with integer
    # equalities. A two-bit intermediate from two one-bit inputs is at
    # most two, so the following addition of a third bit cannot overflow.
    drivers = {bit: dest for dest in adds for bit in dest}
    order = list(TopologicalSorter({
        dest: {drivers[bit] for arg in args for bit in arg if bit in drivers}
        for dest, args in adds.items()
    }).static_order())
    bounds = {("0",): 0}
    for dest in order:
        bounds[dest] = sum(bounds.get(arg, (1 << len(arg)) - 1) for arg in adds[dest])
        if bounds[dest] >= 1 << len(dest):
            raise ValueError(f"possible truncation at {dest}")

    # Expand the whole packed output as an unsigned integer. Both bits
    # of each adder must have consecutive weights before substitution.
    weights = Counter()
    for i, q in enumerate(out):
        weights[captured[q]] += 1 << i
    for dest in reversed(order):
        base = weights[dest[0]]
        for i, bit in enumerate(dest):
            if not base or weights.pop(bit, 0) != base << i:
                raise ValueError(f"wrong sum or carry weight at {dest}")
        for arg in adds[dest]:
            for i, bit in enumerate(arg):
                if bit != "0":
                    weights[bit] += base << i

    if set(weights) != set(products):
        raise ValueError("the reduction does not consume exactly the partial products")
    actual = Counter()
    for bit, (x, y) in products.items():
        actual[launched[x], launched[y]] += weights[bit]
    expected = {}
    for r in range(size):
        for c in range(size):
            offset = 10 * (size * r + c)
            for lane in range(4):
                for i in range(4):
                    for j in range(4):
                        pair = a[16 * r + 4 * lane + i], b[16 * c + 4 * lane + j]
                        expected[pair] = 1 << (offset + i + j)
    for pair in sorted(actual.keys() | expected.keys()):
        weight = expected.get(pair, 0)
        if actual[pair] != weight:
            raise ValueError(f"input bits {pair} have weight {actual[pair]}, expected {weight}")


if __name__ == "__main__":
    for top in ("dot4compact_wave", "tiledcompact_wave"):
        prove(elaborate(top), top.startswith("tiled"))
        print(f"{top} weighted product identity proved")
