"""Generate a raw input stream and verify every FEC result using polynomial evaluation."""

import argparse
from hashlib import sha256
from itertools import zip_longest
import json
from pathlib import Path
from random import Random
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))
from reference.rs544 import K, N, NSYM, T, alpha, encode, mul, syndromes


SEED = 0x544514
MASK80 = (1 << 80) - 1
BUILD = ROOT / "build/fec/bench"


def pack(symbols):
    return sum(x << (10*i) for i, x in enumerate(symbols))


def unpack(word, count=8):
    return [(word >> (10*i)) & 1023 for i in range(count)]


def evaluate(symbols, index):
    root, value = alpha(index), 0
    for digit in symbols:
        value = mul(value, root) ^ digit
    return value


def kernel(data):
    digits = unpack(data)
    results = [evaluate(digits, i) for i in range(NSYM)]
    return f"{evaluate(digits[:4], 17):03x} {results[17]:03x} {pack(results):075x}"


def words(full):
    """Exercise each input column, both polarities, repeated words and dense traffic."""
    rng = Random(SEED)
    alt = MASK80 // 3
    yield from (0, MASK80, 0, MASK80, alt, alt * 2, alt * 2, alt, 0, 0)
    for i in range(80):
        yield 1 << i
        yield MASK80 ^ (1 << i)
    for _ in range((10240 if full else 256) - 170):
        yield rng.getrandbits(80)


def frames(full):
    """Cross the payload/parity boundary and the symbol correction bound."""
    rng = Random(SEED + 1)
    yield "zero", [0] * N
    yield "max", [1023] * N
    data = [rng.randrange(1024) for _ in range(K)]
    clean = encode(data)
    yield "clean", clean
    for index in (0, K-1, K, N-1):
        word = clean.copy()
        word[index] ^= 0x155
        yield f"error_{index}", word
    for count in ([T, T+1] if not full else [*range(1, T+2), 30, 64]):
        word = encode([rng.randrange(1024) for _ in range(K)])
        for i in rng.sample(range(N), count):
            word[i] ^= rng.randrange(1, 1024)
        yield f"corrupt_{count}", word


def fixture(mode):
    full = mode == "full"
    rng = Random(SEED + 2)
    clocks = [(int(i < 2), 0, x) for i, x in enumerate(words(full))]
    # Interrupt both a partial frame and a full one before either result is due.
    for length in (67, 68):
        clocks.extend((0, 1, rng.getrandbits(80)) for _ in range(length))
        clocks.append((1, 1, MASK80))
    records = []
    for index, (name, codeword) in enumerate(frames(full)):
        first = len(clocks)
        for base in range(0, N, 8):
            if index >= 3 and (base == N-8 or rng.randrange(8) == 0):
                clocks.extend((0, 0, rng.getrandbits(80)) for _ in range(rng.randrange(1, 4)))
            clocks.append((0, 1, pack(codeword[base:base+8])))
        records.append(dict(name=name, first=first, last=len(clocks)-1,
                            result=f"{pack(syndromes(codeword)):075x}"))
    return clocks, records


def serialize(clocks):
    return str(len(clocks)) + "\n" + "".join(f"{r} {v} {x:020x}\n" for r, v, x in clocks)


def kernels(clocks):
    return "".join(f"{x:020x} {kernel(x)}\n" for _, _, x in clocks)


def expected(clocks, results):
    """Reassemble by valid count, discard pending answers on synchronous reset."""
    current, pending = [], {}
    for i, (rst, valid, x) in enumerate([*clocks, *((0, 0, 0),)*6]):
        if rst:
            pending.clear()
            current.clear()
        elif valid:
            current.extend(unpack(x))
            if len(current) == N:
                result = pack(syndromes(current))
                for lag, kind in ((2, "W"), (3, "P")):
                    pending[i + lag] = f"{kind} {i+lag} {result:075x}"
                current.clear()
        if 2 <= i < len(clocks) + 2:
            yield f"K {i-2} {results[i-2]}"
        if i in pending:
            yield pending.pop(i)
    if current or pending:
        raise ValueError("incomplete stimulus")


def compare(rows, actual):
    for n, (want, got) in enumerate(zip_longest(rows, actual), 1):
        if want != got:
            raise ValueError(f"line {n} expected {want!r}, got {got!r}")


def contents(mode):
    clocks, frames_ = fixture(mode)
    stream, values = serialize(clocks), kernels(clocks)
    plan = dict(mode=mode, cycles=len(clocks), seed=SEED, frames=frames_,
                stream_sha256=sha256(stream.encode()).hexdigest(),
                kernels_sha256=sha256(values.encode()).hexdigest())
    return clocks, plan, {"fec.hex": stream, "kernels.hex": values,
                          "plan.json": json.dumps(plan, indent=2, sort_keys=True) + "\n"}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--project", required=True, choices=("wave-fec",))
    p.add_argument("--mode", choices=("smoke", "full"), default="smoke")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--generate", action="store_true")
    group.add_argument("--check", type=Path)
    args = p.parse_args()
    cmd = [sys.executable, "-B", "surfing/fec/syndrome/generate.py", "--out", "build/fec/syndrome"]
    subprocess.run([*cmd, *(["--check"] if args.check else [])], cwd=ROOT, check=True)
    clocks, plan, files = contents(args.mode)
    if args.generate:
        BUILD.mkdir(parents=True, exist_ok=True)
        for name, content in files.items():
            path = BUILD / name
            if path.is_symlink():
                raise ValueError(f"linked output {name}")
            path.write_text(content)
        return
    for name, content in files.items():
        if (args.check / name).read_bytes() != content.encode():
            raise ValueError(f"fixture mismatch for {name}")
    results = [row.split(" ", 1)[1] for row in files["kernels.hex"].splitlines()]
    log = (args.check / "fec.log").read_bytes()
    compare(expected(clocks, results), log.decode().splitlines())
    frames_ = len(plan["frames"])
    marker = f"PASS fec_tb cycles={len(clocks)} frames={frames_}"
    if (args.check / "simulation.log").read_text().splitlines().count(marker) != 1:
        raise ValueError(f"missing or duplicate {marker}")
    print(f"PASS {args.project} {args.mode} {len(clocks)} launches per kernel and {frames_} codewords per stream")
    print("fec.log sha256", sha256(log).hexdigest())


if __name__ == "__main__":
    main()
