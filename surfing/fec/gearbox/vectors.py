"""Drive the 1280-bit link and independently score TX, channel and RX beats."""

import argparse
from dataclasses import dataclass
from hashlib import sha256
from itertools import zip_longest
from pathlib import Path
from random import Random
import subprocess
import sys

FEC = Path(__file__).resolve().parents[1]
ROOT = FEC.parents[1]
sys.path.insert(0, str(FEC))
from reference.rs544 import K, M, N, ORDER, T, alpha, encode, mul, syndromes


SEED = 0x800544
CONTINUOUS = 32
GROUPS = CONTINUOUS + 6
ROWS = 17
# Relative to acceptance of the final input row, observed after the edge.
TX_FIRST = 56
RX_FIRST = 349


def impossible_error():
    """A weight-16 error with the first 15 syndromes zero and the next nonzero."""
    coeffs = [1]
    for i in range(T):
        coeffs = [1] + [x ^ mul(y, alpha(i)) for x, y in zip(coeffs[1:] + [0], coeffs)]
    error = coeffs + [0] * (N - len(coeffs))
    values = syndromes(error)
    # Any <=15-error pattern with these 15 leading zeros must be zero
    # because its first weight-many equations form a Vandermonde matrix.
    if not all(coeffs) or any(values[:T]) or not values[T]:
        raise ValueError("bad rejection vector")
    return error


def masks(group, rng):
    if group < 2:
        counts = (0,) * 4
    elif group < 26:
        counts = (T,) * 4
    else:
        counts = ((0, 1, 15, 16), (1, 8, 14, 15), (16, 3, 0, 7), (15, 15, 15, 15))[group % 4]
    for c, count in enumerate(counts):
        if count == T + 1:
            yield impossible_error()
            continue
        error = [0] * N
        if count == T and c == 0:
            positions = range(506, 521)
        elif count == T and c == 1:
            positions = range(N-T, N)
        elif count == T and c == 2:
            positions = [0, 7, 8, 31, 32, 255, 256, 511, 512, 513, 514, 515, 536, 542, 543]
        else:
            positions = rng.sample(range(N), count)
        for i in positions:
            error[i] = rng.randint(1, ORDER)
        yield error


def pack(words, row):
    return sum(word[32*row+i] << (M*(32*c+i))
               for c, word in enumerate(words) for i in range(32))


@dataclass
class Group:
    data: list
    tx: list
    error: list
    rx: list
    corrected: int
    failed: int


def payload(group, rng):
    data = [[rng.randrange(ORDER+1) for _ in range(N)] for _ in range(4)]
    # Nonzero don't-care slots catch accidental use of input parity.
    tx = [encode(word[:K]) for word in data]
    errors = list(masks(group, rng))
    rx, corrected, failed = [], 0, 0
    for c, (word, mask) in enumerate(zip(tx, errors)):
        count = sum(bool(x) for x in mask)
        if count <= T:
            corrected |= count << (4*c)
            rx.append(word)
        else:
            failed |= 1 << c
            rx.append([x ^ y for x, y in zip(word, mask)])
    rows = [[pack(words, i) for i in range(ROWS)] for words in (data, tx, errors, rx)]
    return Group(*rows, corrected, failed)


def fixture(rx_first=RX_FIRST):
    rng = Random(SEED)
    clocks, trace = [], []
    # Reset during simultaneous traffic and restart from bank 0.
    for interrupted, count in ((True, 14), (False, GROUPS)):
        start = len(clocks)
        stimulus = [(1, 1, rng.getrandbits(1280))]
        tx, channel, rx = {}, {}, {}
        for g in range(count):
            word = payload(g, rng)
            for data in word.data:
                if g >= CONTINUOUS and rng.randrange(5) == 0:
                    stimulus.append((0, 0, rng.getrandbits(1280)))
                stimulus.append((0, 1, data))
            final = len(stimulus) - 1
            for r in range(ROWS):
                launch = final + TX_FIRST + r
                last = int(r == ROWS-1)
                tx[launch] = f"{last} {word.tx[r]:0320x}"
                channel[launch+1] = (word.error[r], word.tx[r] ^ word.error[r])
                rx[final + rx_first + r] = (
                    f"{last} {word.corrected:04x} {word.failed:x} {word.rx[r]:0320x}")
        if interrupted:
            stimulus.extend((0, 1, rng.getrandbits(1280)) for _ in range(9))
        else:
            stimulus.extend([(0, 0, 0)] * (RX_FIRST + ROWS + 68))
        for i, (rst, valid, data) in enumerate(stimulus):
            mask, received = channel.get(i, (0, 0))
            clocks.append(f"{rst} {valid} {data:0320x} {mask:0320x}\n")
            if i in channel:
                trace.append(f"C {start+i} {received:0320x}")
            if i in tx:
                trace.append(f"T {start+i} {tx[i]}")
            if i in rx:
                trace.append(f"R {start+i} {rx[i]}")
    return f"{len(clocks)}\n" + "".join(clocks), trace


def compare(expected, actual):
    for line, (want, got) in enumerate(zip_longest(expected, actual), 1):
        if want != got:
            raise ValueError(f"link.log line {line}: expected {want!r}, got {got!r}")


def main(striped_maps=None):
    ap = argparse.ArgumentParser(description=__doc__)
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--generate", action="store_true")
    group.add_argument("--check", type=Path)
    args = ap.parse_args()
    for part in ("syndrome", "encoder", "eval"):
        cmd = [sys.executable, "-B", str(FEC / part / "generate.py")]
        subprocess.run(cmd + (["--check"] if args.check else []), cwd=ROOT, check=True)
    if striped_maps:
        striped_maps(check=bool(args.check))
    text, trace = fixture(180 if striped_maps else RX_FIRST)
    if args.generate:
        dest = ROOT / "build/fec/link"
        dest.mkdir(parents=True, exist_ok=True)
        path = dest / "link.hex"
        if path.is_symlink():
            raise ValueError(f"linked output {path}")
        path.write_text(text)
        return
    if (args.check / "link.hex").read_bytes() != text.encode():
        raise ValueError("link stimulus differs from the generated fixture")
    log = (args.check / "link.log").read_bytes()
    compare(trace, log.decode().splitlines())
    top = "fec_striped_tb" if striped_maps else "fec_link_tb"
    marker = f"PASS {top} frames={GROUPS}"
    if (args.check / "simulation.log").read_text().splitlines().count(marker) != 1:
        raise ValueError(f"missing or duplicate {marker}")
    print(f"PASS {GROUPS} groups, {4*GROUPS} codewords, {CONTINUOUS*ROWS} consecutive link beats")
    print("link.log sha256", sha256(log).hexdigest())


if __name__ == "__main__":
    main()
