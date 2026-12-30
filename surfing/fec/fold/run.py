"""Compare all six registered streams to independent 544-symbol polynomial evaluation."""

from argparse import ArgumentParser
from hashlib import sha256
from itertools import zip_longest
import json
from pathlib import Path
from random import Random

import generate
from reference.rs544 import K, N, encode, syndromes
from syndrome.generate import sources

LATENCIES = (2, 3, 5, 6, 6, 7)
SEED = 0x544_514_30


def packed(symbols):
    return sum(v << (10*i) for i, v in enumerate(symbols))


def vectors():
    rng = Random(SEED)
    yield 1, 0, 0
    # Abandon a group, nearly complete frames and every post-frame stage.
    for n in [1, 2, 3, 4, 32, 65, 66, 67, *range(68, 76)]:
        for _ in range(n):
            yield 0, 1, rng.getrandbits(80)
        yield 1, 1, rng.getrandbits(80)
    for frame in range(48):
        if frame < 2:
            digits = [1023 * frame] * N
        elif frame < 10:
            digits = [0] * N
            digits[(frame-2)*68 + frame%8] = 1 << frame
        elif frame < 26:
            digits = encode([rng.randrange(1024) for _ in range(K)])
            for i in rng.sample(range(N), frame-10):
                digits[i] ^= rng.randrange(1, 1024)
        else:
            digits = [rng.randrange(1024) for _ in range(N)]
        for i in range(0, N, 8):
            if 26 <= frame < 44:
                for _ in range(rng.randrange(4)):
                    yield 0, 0, rng.getrandbits(80)
            yield 0, 1, packed(digits[i:i+8])
    for _ in range(10):
        yield 0, 0, rng.getrandbits(80)


def expectations(rows):
    digits, pending = [], {}
    for n, (rst, valid, data) in enumerate(rows):
        if rst:
            digits.clear()
            pending.clear()
        elif valid:
            digits.extend(data >> (10*i) & 1023 for i in range(8))
            if len(digits) == N:
                value = packed(syndromes(digits))
                for slot, latency in enumerate(LATENCIES):
                    pending.setdefault(n+latency, {})[slot] = value
                digits.clear()
        due = pending.pop(n, {})
        mask = sum(1 << slot for slot in due)
        yield f"{n} {mask:02x}" + "".join(f" {due[k]:075x}" for k in sorted(due))
    if digits or pending:
        raise ValueError("incomplete final drain")


def generate_files(rows):
    generate.generate(generate.BUILD)
    rtl = sources(width=8)
    for name, data in rtl.items():
        (generate.BUILD / name).write_text(data)
    text = f"{len(rows)}\n" + "".join(f"{r} {v} {d:020x}\n" for r, v, d in rows)
    (generate.BUILD / "fold.hex").write_text(text)


def check(rows, work):
    lines = list(expectations(rows))
    if work:
        with (work / "fold.log").open() as log:
            for n, (want, actual) in enumerate(zip_longest(lines, log)):
                if actual is None or want != actual.strip().lower():
                    raise ValueError(f"cycle {n}: expected {want}, observed {actual}")
    masks = [int(line.split()[1], 16) for line in lines]
    frames = [sum((m >> j) & 1 for m in masks) for j in range(6)]
    result = dict(cycles=len(rows), accepted=sum(v and not r for r,v,_ in rows),
                  gaps=sum(not r and not v for r,v,_ in rows), resets=sum(r for r,_,_ in rows),
                  frames=frames, last_to_output=list(LATENCIES),
                  log_sha256=sha256(("\n".join(lines) + "\n").encode()).hexdigest())
    print(json.dumps(result))
    print("Checked FEC log" if work else "Generated reference schedule")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--generate", action="store_true")
    mode.add_argument("--check", type=Path)
    mode.add_argument("--reference", action="store_true")
    args = parser.parse_args()
    samples = list(vectors())
    if args.generate:
        generate_files(samples)
    else:
        check(samples, args.check)
