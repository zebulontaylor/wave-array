"""Check all bank routes and returned roots against the external 128-symbol stream."""

import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path
from random import Random
import subprocess
import sys

from run import BUILD, ROOT, SEED, compare, pack, syndromes, unpack
from reference.vectors import vectors


def clocks():
    rng = Random(SEED + 3)
    yield 1, 0, 0
    # Cancel a completed group in flight and interrupt the next group at
    # each possible beat. Input valid remains high on the reset edge.
    for stop in range(17):
        for _ in range(17 + stop):
            yield 0, 1, rng.getrandbits(1280)
        yield 1, 1, rng.getrandbits(1280)
    cases = [received for _, _, received, _ in vectors()]
    for group in range(32):
        words = [cases[(4*group+c) % len(cases)].copy() for c in range(4)]
        for c, word in enumerate(words):
            # Distinguish even clean codewords by a known error location.
            word[(4 * group + c) % 544] ^= 1 + 4*group + c
        for row in range(17):
            if group >= 24 and (row == 16 or rng.randrange(4) == 0):
                for _ in range(rng.randrange(1, 4)):
                    yield 0, 0, rng.getrandbits(1280)
            yield 0, 1, pack(sym for word in words for sym in word[32*row:32*row+32])
    for _ in range(80):
        yield 0, 0, rng.getrandbits(1280)


def image(inputs):
    return str(len(inputs)) + "\n" + "".join(f"{r} {v} {x:0320x}\n" for r, v, x in inputs)


def expected(inputs):
    """Route 17 parallel rows into four sequential engines per receiving bank."""
    active, retire = {}, {}
    bank, group = 0, []
    for i, (rst, valid, value) in enumerate(inputs):
        if rst:
            active.clear()
            retire.clear()
            bank, group = 0, []
        elif valid:
            group.append(unpack(value, 128))
            if len(group) == 17:
                words = [[x for row in group for x in row[32*c:32*c+32]] for c in range(4)]
                for j in range(68):
                    part = pack(x for word in words for x in word[8*j:8*j+8])
                    slot = active.setdefault(i+j+1, {})
                    if bank in slot:
                        raise ValueError("routing collision")
                    slot[bank] = part
                result = pack(y for word in words for y in syndromes(word))
                for lag, kind in ((72, "W"), (73, "P")):
                    retire[i+lag] = f"{kind} {i+lag} {result:0300x}"
                bank, group = (bank+1) % 4, []
        route = active.pop(i, {})
        tag = sum(1 << b for b in route)
        bus = sum(part << (320*b) for b, part in route.items())
        yield f"B {i} {tag:x} {bus:0320x}"
        if i in retire:
            yield retire.pop(i)
    if active or retire or group:
        raise ValueError("test did not drain")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--generate", action="store_true")
    group.add_argument("--check", type=Path)
    args = p.parse_args()
    cmd = [sys.executable, "-B", "surfing/fec/syndrome/generate.py", "--out", "build/fec/syndrome"]
    subprocess.run([*cmd, *(["--check"] if args.check else [])], cwd=ROOT, check=True)
    inputs = list(clocks())
    text = image(inputs)
    if args.generate:
        BUILD.mkdir(parents=True, exist_ok=True)
        (BUILD / "bank.hex").write_text(text)
        return
    if (args.check / "bank.hex").read_text() != text:
        raise ValueError("stale bank vectors")
    trace = (args.check / "bank.log").read_bytes()
    rows = trace.decode().splitlines()
    compare(expected(inputs), rows)
    counts = Counter(row[0] for row in rows)
    full = sum(row.split()[2] == "f" for row in rows if row.startswith("B "))
    if not full or counts["W"] != 32 or counts["P"] != 32:
        raise ValueError("missing simultaneous bank activity or completions")
    if "PASS fec_bank_tb frames=128" not in (args.check / "simulation.log").read_text().splitlines():
        raise ValueError("wrong completed frame count")
    print(f"PASS wave-fec-bank {len(inputs)} clocks, {full} clocks with 16 active engines, 128 frames per design")
    print("bank.log sha256", sha256(trace).hexdigest())


if __name__ == "__main__":
    main()
