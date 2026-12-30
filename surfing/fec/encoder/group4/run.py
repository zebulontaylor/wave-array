#!/usr/bin/env python3
"""Reuse the accepted baseline traffic with the grouped encoder's four-edge deadline."""

import argparse
from collections import deque
from hashlib import sha256
from itertools import zip_longest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from encoder.group4.generate import BUILD, RTL, source
from encoder.run import CONTINUOUS, GAPPED, cycles


def vector_rows():
    delay = deque([(0, 0)] * 3)
    for rst, offered, _, data, credit, _, _, valid, answer in cycles():
        if rst:
            delay = deque([(0, 0)] * 3)
        yield rst, int(offered and credit), data, *delay.popleft()
        delay.append((valid, answer))
    if any(valid for valid, _ in delay):
        raise ValueError("grouped fixture still has results in flight")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    actions = ap.add_mutually_exclusive_group(required=True)
    actions.add_argument("--generate", action="store_true")
    actions.add_argument("--check", type=Path)
    args = ap.parse_args()
    rows = list(vector_rows())
    text = str(len(rows)) + "\n" + "".join(
        f"{r} {v} {data:020x} {present} {answer:020x}\n"
        for r, v, data, present, answer in rows)
    files = {RTL: source(), "encoder.hex": text}
    if args.generate:
        BUILD.mkdir(parents=True, exist_ok=True)
        for name, body in files.items():
            path = BUILD / name
            if path.is_symlink():
                raise ValueError(f"unexpected symlink {path}")
            path.write_text(body)
        return
    for name, body in files.items():
        if (args.check / name).read_bytes() != body.encode():
            raise ValueError(f"fixture mismatch for {name}")
    trace = (args.check / "group4.log").read_bytes()
    expected = (f"{i} {p} {answer:020x}" for i, (_, _, _, p, answer) in enumerate(rows))
    for want, got in zip_longest(expected, trace.decode().splitlines()):
        if want != got:
            raise ValueError(f"expected {want!r}, got {got!r}")
    marker = f"PASS fec_tx_group_tb frames={CONTINUOUS + GAPPED}"
    if (args.check / "simulation.log").read_text().splitlines().count(marker) != 1:
        raise ValueError(f"expected one occurrence of {marker}")
    print(f"PASS group4 TX {len(rows)} cycles, {CONTINUOUS*68} continuous beats, {GAPPED} gapped frames")
    print("group4.log sha256", sha256(trace).hexdigest())


if __name__ == "__main__":
    main()
