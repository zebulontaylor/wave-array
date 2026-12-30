"""Bind the 950 ps TX and RX event maps to all 16 banked link engines."""

import argparse
from hashlib import sha256
from pathlib import Path
from random import Random
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from gearbox.vectors import ROWS, SEED, compare, payload
from reference.rs544 import NSYM, alpha, mul
from rx.roundtrip import BUILD, prepare


GROUPS = 12


def link():
    """Keep the bank selectors and pipeline wiring. Only change map bindings."""
    body = (HERE/"fec_link.sv").read_text()
    for old, new in (
        ("fec_rx #(.PIPELINED(PIPELINED)) rx(",
         "fec_rx #(.SYNDROME_LATENCY(2), .EVAL_LATENCY(2)) rx("),
        ("fec_encode_stream #(.PIPELINED(PIPELINED)) tx(", "fec_projected_tx tx("),
    ):
        if body.count(old) != 1:
            raise ValueError(f"unexpected link instance: {old}")
        body = body.replace(old, new)
    return body


def partial(chunk):
    """Evaluate the eight transmitted coefficients at each of the 30 roots."""
    answer = 0
    for j in range(NSYM):
        root, value = alpha(j), 0
        for i in range(8):
            value = mul(value, root) ^ ((chunk >> (10*i)) & 1023)
        answer |= value << (10*j)
    return answer


def probe(tick, channel):
    """Every bank must have useful chunks on both this edge and its predecessor."""
    words, roots = 0, 0
    for b in range(4):
        for earlier in (0, 1):
            elapsed = tick - earlier - (92 + ROWS*b)
            group = 4 * (elapsed // 68) + b
            if not 0 <= group < GROUPS:
                return None
            row, offset = divmod(elapsed % 68, 4)
            bus = channel[ROWS*group + row]
            for c in range(4):
                index = 4*b+c
                chunk = (bus >> (320*c + 80*offset)) & ((1 << 80)-1)
                if earlier:
                    roots |= partial(chunk) << (300*index)
                else:
                    words |= chunk << (80*index)
    return f"P {tick} {words:0320x} {roots:01200x}"


def fixture():
    rng = Random(SEED+1)
    groups = [payload(g, rng) for g in [0, *range(2, 11), 26, 27]]
    tx = [row for word in groups for row in word.tx]
    masks = [row for word in groups for row in word.error]
    channel = [x ^ y for x, y in zip(tx, masks)]
    source = [row for word in groups for row in word.data]
    n = len(source)
    clocks, records = [], []
    # Reset at 0, first input sampled at 1. RX captures the TX row one
    # edge after presentation. Three two-cycle RX maps add three clocks.
    for i in range(369 + n + 8):
        data = source[i-1] if 1 <= i <= n else 0
        mask = masks[i-74] if 74 <= i < 74+n else 0
        clocks.append(f"{int(i==0)} {int(1<=i<=n)} {data:0320x} {mask:0320x}")
        if 74 <= i < 74+n:
            records.append(f"C {i} {channel[i-74]:0320x}")
        if 73 <= i < 73+n:
            records.append(f"T {i} {int((i-73)%ROWS==16)} {tx[i-73]:0320x}")
        if 369 <= i < 369+n:
            g, r = divmod(i-369, ROWS)
            word = groups[g]
            records.append(f"R {i} {int(r==16)} {word.corrected:04x} {word.failed:x} {word.rx[r]:0320x}")
        overlap = probe(i, channel)
        if overlap is not None:
            records.append(overlap)
    return str(len(clocks))+"\n"+"\n".join(clocks)+"\n", records


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--generate", action="store_true")
    mode.add_argument("--check", type=Path)
    args = ap.parse_args()
    prepare(True, bool(args.check))
    image, rows = fixture()
    files = {"link.hex": image, "fec_link_projected.sv": link()}
    if args.generate:
        folder = BUILD / "link_projected"
        folder.mkdir(exist_ok=True, parents=True)
        for name, body in files.items():
            path = folder/name
            if path.is_symlink():
                raise ValueError(f"linked projection file {name}")
            path.write_text(body)
        return
    for name, body in files.items():
        if (args.check/name).read_bytes() != body.encode():
            raise ValueError(f"changed projection file {name}")
    log = (args.check/"link.log").read_bytes()
    compare(rows, log.decode().splitlines())
    marker = f"PASS fec_projected_tb frames={GROUPS}"
    if (args.check/"simulation.log").read_text().splitlines().count(marker) != 1:
        raise ValueError(f"missing or duplicate {marker}")
    probes = sum(row.startswith("P ") for row in rows)
    print(f"PASS {4*GROUPS} codewords, {ROWS*GROUPS} consecutive rows, "
          f"{probes} simultaneous overlaps across all 16 syndrome engines")
    print("link.log sha256", sha256(log).hexdigest())


if __name__ == "__main__":
    main()
