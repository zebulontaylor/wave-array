#!/usr/bin/env python3
"""Check correction streams against injected errors, without using the RTL's inverse chain."""

import argparse
from collections import Counter
from hashlib import sha256
from itertools import zip_longest
from pathlib import Path
from random import Random
import sys

from generate import generate

HERE = Path(__file__).resolve().parent
BUILD = HERE.parents[2] / "build/fec/eval"
sys.path.insert(0, str(HERE.parent))
from reference.rs544 import N, T, alpha, mul


def pack(digits):
    return sum(digit << (10*i) for i, digit in enumerate(digits))


def product(points, scale):
    """Ascending coefficients of scale times the product of (1 + X_i z)."""
    coeffs = [scale]
    for x in points:
        coeffs = [a ^ mul(b, x) for a, b in zip(coeffs+[0], [0]+coeffs)]
    return coeffs


def key(changes, scale):
    # Each error contributes e_i / (1 + X_i z) to the syndrome series.
    points = [alpha(N-1-pos) for pos, _ in changes]
    if len(set(points)) != len(points) or not 0 <= len(points) <= T or not scale:
        raise ValueError("invalid set of correctable errors")
    locator = product(points, scale)
    evaluator = [0] * T
    correction = [0] * N
    for i, (pos, magnitude) in enumerate(changes):
        correction[pos] = magnitude
        term = product(points[:i]+points[i+1:], mul(scale, magnitude))
        for j, coeff in enumerate(term):
            evaluator[j] ^= coeff
    beats = []
    for start in range(0, N, 8):
        chunk = correction[start:start+8]
        beats.append((pack(chunk), sum(x != 0 for x in chunk), 0))
    return pack(locator), pack(evaluator), beats


def cases():
    rng = Random(0xF0A544)
    yield key([], 1)
    for index in [0, 7, 8, 513, 514, 543]:
        yield key([(index, 1023)], 1023)
    for degree in range(1, T+1):
        for _ in range(2):
            positions = rng.sample(range(N), degree)
            yield key([(i, rng.randrange(1, 1024)) for i in positions], rng.randrange(1, 1024))
    # Cover all positions, every nonzero magnitude and eight roots in one beat.
    for base in range(0, 1023, 8):
        errors = [(v % N, v+1) for v in range(base, min(1023, base+8))]
        yield key(errors, rng.randrange(1, 1024))

    # Malformed key controls distinguish a repeated root from a simple zero
    # with no magnitude. Both report one failed beat and no correction.
    for index, repeated in [(0, True), (543, False)]:
        x = alpha(N-1-index)
        beats = [(0, 0, 0)] * (N//8)
        beats[index//8] = (0, 1, 1)
        yield pack(product([x, x] if repeated else [x], 1)), int(repeated), beats
    yield 0, 0, [(0, 8, 1)] * (N//8)


def fixture():
    rng = Random(0x54468)
    stimuli = []
    due = {"W": {}, "P": {}}
    frames = list(cases())

    def reset():
        for stream in due.values():
            for cycle in [i for i in stream if i >= len(stimuli)]:
                del stream[cycle]
        stimuli.append((1, 1, rng.getrandbits(160), rng.getrandbits(150)))

    def launch(frame, length):
        locator, evaluator, beats = frame
        for mode, latency in (("W", 18), ("P", 19)):
            for index, beat in enumerate(beats):
                when = len(stimuli) + latency + index
                if when in due[mode]:
                    raise ValueError("overlapping expected output beats")
                due[mode][when] = beat
        stimuli.append((0, 1, locator, evaluator))
        stimuli.extend((0, 0, rng.getrandbits(160), rng.getrandbits(150))
                       for _ in range(length-1))

    reset()
    for length in (1, 17, 37, 85):
        launch(frames[37], length)
        reset()
    for i, frame in enumerate(frames):
        launch(frame, 68 + (rng.randrange(1, 7) if i % 9 == 2 else 0))
    stimuli.extend([(0, 0, 0, 0)]*24)
    records = []
    for cycle in range(len(stimuli)):
        for mode in ("W", "P"):
            if cycle in due[mode]:
                data, count, failed = due[mode][cycle]
                records.append(f"{mode} {cycle} {data:020x} {count} {failed}")
    body = f"{len(stimuli)} {len(frames)} {len(due['W'])} {len(due['P'])}\n"
    body += "".join(f"{r} {v} {loc:040x} {ev:038x}\n" for r,v,loc,ev in stimuli)
    return body, records


def verify(records, path):
    counts = Counter()
    for i, (row, want) in enumerate(zip_longest(path.read_text().splitlines(), records), 1):
        if row != want:
            raise SystemExit(f"eval.log line {i}, expected {want!r}, got {row!r}")
        counts[row[0]] += 1
    print(f"Verified {counts['W']} wave and {counts['P']} pipeline beats, "
          f"including resets, all 544 positions and all 1023 nonzero magnitudes")
    print("eval.log sha256", sha256(path.read_bytes()).hexdigest())


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--generate", action="store_true")
    mode.add_argument("--check", type=Path)
    args = ap.parse_args()
    body, records = fixture()
    generate(BUILD, check=not args.generate)
    image = BUILD / "eval.hex"
    if args.generate:
        image.write_text(body)
        print("Generated", image, "with", len(records), "expected records")
    else:
        if image.read_text() != body:
            raise SystemExit(f"changed FEC stimulus {image}")
        verify(records, args.check / "eval.log")


if __name__ == "__main__":
    main()
