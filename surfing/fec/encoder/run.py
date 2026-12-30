#!/usr/bin/env python3
"""Create cycle-by-cycle RS encoder oracles and compare retrieved CAE traces."""

import argparse
from collections import deque
from hashlib import sha256
from itertools import zip_longest
import json
from pathlib import Path
from random import Random

if __package__:
    from .generate import BUILD, MAPS, maps
else:
    from generate import BUILD, MAPS, maps
from reference.annex import examples
from reference.rs544 import K, N, NSYM, encode, syndromes

CONTINUOUS = 148
GAPPED = 8
SEED = 0x544514E
MASK = (1 << 80) - 1


def pack(symbols):
    return sum(x << (10*i) for i, x in enumerate(symbols))


def words(rng):
    for name, data, word in examples():
        if encode(data) != word:
            raise ValueError(f"mismatch with {name}")
        yield word
    yield encode([0] * K)
    yield encode([1023] * K)
    yield encode([0x155, 0x2aa] * (K // 2))
    yield encode(list(range(K)))
    for pos in (0, 1, 2, 7, 8, 511, 512, 513):
        data = [0] * K
        data[pos] = 1023
        yield encode(data)
    for _ in range(CONTINUOUS + GAPPED - 16):
        yield encode([rng.randrange(1024) for _ in range(K)])


def cycles():
    """Predict credit reservations and visible outputs from accepted beats only."""
    rng = Random(SEED)
    pending = deque()
    captured = None
    rows = []

    def drive(rst, valid, ready, data, expected=None):
        nonlocal captured
        now = len(rows)
        if rst:
            pending.clear()
            captured = None
        accept = not rst and len(pending) < 4
        # Slots stay reserved through the edge that consumes their contents.
        visible = pending[0][1] if pending and now >= pending[0][0] else None
        rows.append((rst, valid, ready, data, int(accept), int(visible is not None),
                     visible or 0, int(captured is not None), captured or 0))
        if ready and visible is not None:
            pending.popleft()
        captured = expected if valid and accept else None
        if captured is not None:
            pending.append((now + 3, captured))
        return valid and accept

    drive(1, 0, 0, 0)
    # Flush a full stalled queue and several pending mixed/parity beats.
    for length in (4, 64, 65, 67):
        word = encode([rng.randrange(1024) for _ in range(K)])
        for i in range(length):
            data = pack(word[8*i:8*i+8])
            if not drive(0, 1, int(length != 4), data, data):
                raise ValueError("unexpected stall in reset prefix")
        drive(1, 1, 0, MASK)

    for frame, word in enumerate(words(rng)):
        if syndromes(word) != [0] * NSYM:
            raise ValueError(f"expected word {frame} has nonzero syndrome")
        # Poison all parity slots, including the six on the last payload beat.
        source = word[:K] + [p ^ 1023 for p in word[K:]]
        for i in range(0, N, 8):
            data, answer = pack(source[i:i+8]), pack(word[i:i+8])
            if frame < CONTINUOUS:
                if not drive(0, 1, 1, data, answer):
                    raise ValueError("continuous launch lost credit")
            else:
                gaps = 3 if i >= 512 else rng.randrange(4)
                for _ in range(gaps):
                    drive(0, 0, rng.randrange(2), rng.getrandbits(80))
                if frame == CONTINUOUS and i == 512:
                    for _ in range(32):
                        drive(0, 0, 0, rng.getrandbits(80))
                while not drive(0, 1, rng.randrange(2), data, answer):
                    pass
    for _ in range(6):
        drive(0, 0, 1, 0)
    if pending or captured is not None:
        raise ValueError("incomplete drain")
    return rows


def fixture(rows):
    return str(len(rows)) + "\n" + "".join(
        f"{r} {v} {o} {x:020x} {a} {q} {y:020x} {p} {z:020x}\n"
        for r, v, o, x, a, q, y, p, z in rows)


def make_files(rows, pulses):
    source = maps()
    files = {MAPS: source, "encoder.hex": fixture(rows)}
    if pulses:
        from pulses.adapter import model
        from pulses.register import wrapper
        top, widths = "fec_tx_tail_wave", (80, 140)
        event, report = model(top, source, widths)
        pulse = event + "\n" + wrapper(top, widths, report["depth"], name="fec_tx_tail_registered")
        files["fec_tx_tail_pulses.sv"] = pulse
        files["pulses.json"] = json.dumps(report, indent=2, sort_keys=True) + "\n"
    return files


def check(logs, rows, pulses):
    for name, source in make_files(rows, pulses).items():
        if (logs / name).read_bytes() != source.encode():
            raise ValueError(f"fixture mismatch for {name}")
    trace = (logs / "encoder.log").read_bytes()
    expected = (f"{i} {a} {q} {y:020x} {p} {z:020x}"
                for i, (_, _, _, _, a, q, y, p, z) in enumerate(rows))
    for want, got in zip_longest(expected, trace.decode().splitlines()):
        if want != got:
            raise ValueError(f"expected {want!r}, received {got!r}")
    markers = [f"PASS fec_tx_tb frames={CONTINUOUS + GAPPED}"]
    if pulses:
        markers.append(f"PASS fec_tx_pulses launches={len(rows)}")
    simulation = (logs / "simulation.log").read_text().splitlines()
    for marker in markers:
        if simulation.count(marker) != 1:
            raise ValueError(f"expected one occurrence of {marker}")
    print(f"PASS TX {len(rows)} cycles, {CONTINUOUS*68} consecutive beats, "
          f"{GAPPED} stalled frames, four IEEE Annex 172A words")
    print("encoder.log sha256", sha256(trace).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pulses", action="store_true")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--generate", action="store_true")
    action.add_argument("--check", type=Path)
    args = parser.parse_args()
    rows = cycles()
    if args.generate:
        BUILD.mkdir(parents=True, exist_ok=True)
        for name, source in make_files(rows, args.pulses).items():
            path = BUILD / name
            if path.is_symlink():
                raise ValueError(f"unexpected symlink {path}")
            path.write_text(source)
    else:
        check(args.check, rows, args.pulses)


if __name__ == "__main__":
    main()
