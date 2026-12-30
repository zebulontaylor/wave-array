#!/usr/bin/env python3
"""Prove the emitted XOR maps and all 5140 columns of the split encoder."""

from functools import cache, reduce
import json
from operator import xor
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

if __package__:
    from .generate import maps
else:
    from generate import maps


def coefficients(module, registers):
    """Trace each output to the input bank, counting registers on every path."""
    ports = module["ports"]
    inputs = {bit: 1 << i for i, bit in enumerate(ports["data"]["bits"])}
    drivers = {}
    for cell in module["cells"].values():
        pins = cell["connections"]
        if cell["type"] == "$xor":
            (out,) = pins["Y"]
            (a,), (b,) = pins["A"], pins["B"]
            drivers[out] = (a, b)
        elif cell["type"] == "$dff" and pins["CLK"] == ports["clk"]["bits"]:
            if int(cell["parameters"]["CLK_POLARITY"], 2) != 1:
                raise ValueError("negative-edge register")
            for q, d in zip(pins["Q"], pins["D"], strict=True):
                drivers[q] = (d,)
        else:
            raise ValueError(f"unexpected cell {cell['type']}")

    @cache
    def trace(bit, left):
        if bit in inputs:
            if left:
                raise ValueError("wrong map latency")
            return inputs[bit]
        stage = drivers[bit]
        if len(stage) == 1:
            return trace(stage[0], left - 1)
        return trace(stage[0], left) ^ trace(stage[1], left)

    return [[i for i in range(len(inputs)) if trace(bit, registers) >> i & 1]
            for bit in ports["result"]["bits"]]


def read_maps(source):
    with TemporaryDirectory() as name:
        folder = Path(name)
        (folder / "maps.sv").write_text(source)
        subprocess.run(["yosys", "-qp", "read_verilog -sv maps.sv; proc; opt_clean; write_json maps.json"],
                       cwd=folder, check=True)
        modules = json.loads((folder / "maps.json").read_text())["modules"]
    head = coefficients(modules["fec_tx_head"], 0)
    tail = coefficients(modules["fec_tx_tail_wave"], 2)
    if len(head) != 160 or len(tail) != 140 or tail != coefficients(modules["fec_tx_tail_pipe"], 3):
        raise ValueError("misaligned head, wave or pipeline maps")
    return head + tail


def encode_basis(rows):
    """Each integer is the exact XOR support in the 5140 independent message bits."""
    payload = [1 << i for i in range(5140)]
    aligned = [0] * 60 + payload
    transmitted = payload[:5120]
    past = [[0] * 320] * 4
    head = [0] * 80
    for i in range(68):
        feedback = [0] * 80 if i > 64 else [x ^ y for x, y in zip(aligned[80*i:80*i+80], head)]
        value = [reduce(xor, (feedback[b] for b in row), 0) for row in rows] + [0] * 20
        past = [value, *past[:3]]
        previous = head
        head = [reduce(xor, (past[j][80*j + bit] for j in range(4))) for bit in range(80)]
        if i >= 64:
            transmitted.extend(payload[5120:] if i == 64 else previous[60:])
            transmitted.extend(head[:60])
    if len(transmitted) != 5440 or transmitted[:5140] != payload:
        raise ValueError("systematic packing failed")
    return transmitted


def syndromes(word):
    """Evaluate at 1, x, ..., x^29 independently using x^10 = x^3 + 1."""
    for j in range(30):
        acc = [0] * 10
        for i in range(0, 5440, 10):
            for _ in range(j):
                acc = [acc[9]] + acc[:9]
                acc[3] ^= acc[0]
            acc = [x ^ y for x, y in zip(acc, word[i:i+10])]
        yield acc


def main():
    rows = read_maps(maps())
    word = encode_basis(rows)
    for index, bits in enumerate(syndromes(word)):
        if any(bits):
            raise ValueError(f"nonzero syndrome at root {index}")
    without_tail = encode_basis(rows[:160] + [[]] * 140)
    if without_tail == word:
        raise ValueError("tail did not influence parity")
    print("PASS equal registered tail maps, 5140 systematic basis bits, 30 zero syndromes")
    print("Suppressing the tail changes", sum(a != b for a, b in zip(word, without_tail)),
          "parity bit functions")


if __name__ == "__main__":
    main()
