"""Unsigned arithmetic references for the combinational benchmarks."""

import json
from pathlib import Path


MANIFEST = json.loads(Path(__file__).with_name("manifest.json").read_text())


def evaluate(top: str, inputs: dict[str, int]) -> dict[str, int]:
    """Return named results for the default parameters and one set of port values."""
    if top not in MANIFEST:
        raise ValueError(f"unknown kernel {top}")
    widths = MANIFEST[top]["inputs"]
    if inputs.keys() != widths.keys():
        raise ValueError(f"{top} requires inputs {list(widths)}")
    for name, width in widths.items():
        value = inputs[name]
        if not isinstance(value, int) or not 0 <= value < 1 << width:
            raise ValueError(f"{top}.{name} requires an unsigned {width}-bit integer")

    if top == "dot4":
        a, b = inputs["a"], inputs["b"]
        return {"sum": sum((a >> i & 15) * (b >> i & 15) for i in range(0, 16, 4))}
    if top == "mul8":
        return {"product": inputs["a"] * inputs["b"]}
    if top == "add16":
        return {"sum": inputs["a"] + inputs["b"]}
    if top == "popcount16":
        return {"count": inputs["data"].bit_count()}
    if top == "sum8":
        return {"total": sum(inputs["data"] >> i & 15 for i in range(0, 32, 4))}
    raise ValueError(f"missing reference for {top}")
