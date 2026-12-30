"""Drive the TX pulse feedback, channel mask and RX pulse decoder on one clock."""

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
BUILD = ROOT / "build/fec"
sys.path.insert(0, str(HERE.parent))
from decoder import decode, overload
from reference.rs544 import K, N, T, encode

BEATS = N // 8
FAULT_WORD = 6


def chunks(word):
    return [sum(v << (10*i) for i, v in enumerate(word[j:j+8])) for j in range(0, N, 8)]


def fixture():
    rng = Random(0x800544)
    cases = ([], [0], rng.sample(range(N), T), range(K-7, K+8),
             range(N-T, N), None, [0], [])
    source, transmitted, channel, outputs = [], [], [], []
    for tag, positions in enumerate(cases):
        # The first two symbols identify the frame independently of payload.
        data = [0x355, tag] + [rng.getrandbits(10) for _ in range(K-2)]
        clean = encode(data)
        received = clean.copy()
        if positions is None:
            received = list(overload(clean))
        else:
            for position in positions:
                received[position] ^= rng.randrange(1, 1024)
        decoded = decode(received)
        if (decoded.failed != (positions is None) or
                decoded.word != tuple(received if decoded.failed else clean) or
                decoded.corrected != len(positions or ())):
            raise ValueError(f"invalid channel fixture at tag {tag}")
        # All 30 parity slots carry incorrect values. Only TX can supply them.
        source.extend(chunks(data + [p ^ 1023 for p in clean[K:]]))
        transmitted.extend(chunks(clean))
        channel.extend(chunks(received))
        failed = decoded.failed or tag == FAULT_WORD
        result = received if failed else clean
        count = 0 if failed else decoded.corrected
        outputs.extend((int(failed), count, int(i == BEATS-1), x)
                       for i, x in enumerate(chunks(result)))

    # Sample just before the rising edge. TX input starts at 1, the channel
    # transfers at 3 and the first checked result transfers 225 ticks later.
    first = 3
    out = first + 225
    corrupt = first + FAULT_WORD*BEATS + 222
    rows, events = [], []
    for i in range(out + len(outputs) + 4):
        valid = 1 <= i <= len(source)
        data = source[i-1] if valid else 0
        mask = 0
        if i == corrupt:
            events.append(f"F {i}")
        if first <= i < first+len(source):
            tx = transmitted[i-first]
            rx = channel[i-first]
            mask = tx ^ rx
            events.append(f"T {i} {tx:020x} {rx:020x}")
        if out <= i < out+len(source):
            failed, count, last, result = outputs[i-out]
            events.append(f"R {i} {failed} {count:x} {last} {result:020x}")
        rows.append(f"{int(i==0)} {int(valid)} {data:020x} {mask:020x} {int(i==corrupt)}")
    return str(len(rows))+"\n"+"\n".join(rows)+"\n", events, len(cases)


def prepare(projected, check):
    scripts = ["syndrome/generate.py", "eval/generate.py", "encoder/generate.py"]
    if projected:
        scripts.extend(("pulses/projected.py", "pulses/projected_tx.py"))
    else:
        scripts.append("pulses/register.py")
    for script in scripts:
        cmd = [sys.executable, "-B", str(HERE.parent/script)]
        subprocess.run(cmd + (["--check"] if check else []), cwd=ROOT, check=True)
    if not projected:
        from pulses.adapter import model
        from pulses.register import wrapper
        top, widths = "fec_tx_tail_wave", (80, 140)
        source = (BUILD/"encoder/fec_tx_maps.sv").read_text()
        event, report = model(top, source, widths)
        pulse = event + "\n" + wrapper(top, widths, report["depth"], name="fec_tx_tail_registered")
        for name, body in (("fec_tx_tail_pulses.sv", pulse),
                           ("pulses.json", json.dumps(report, sort_keys=True, indent=2)+"\n")):
            path = BUILD/"encoder"/name
            if path.is_symlink():
                raise ValueError(f"linked TX output {name}")
            if check:
                if path.read_text() != body:
                    raise ValueError(f"changed TX output {name}")
            else:
                path.write_text(body)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--generate", action="store_true")
    mode.add_argument("--check", type=Path)
    parser.add_argument("--projected", action="store_true")
    args = parser.parse_args()
    prepare(args.projected, args.check)
    body, rows, frames = fixture()
    if args.generate:
        path = BUILD/"rx/roundtrip.hex"
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_symlink():
            raise ValueError("linked round-trip input")
        path.write_text(body)
        return
    if (args.check/"roundtrip.hex").read_bytes() != body.encode():
        raise ValueError("round-trip input mismatch")
    log = (args.check/"roundtrip.log").read_bytes()
    for i, (want, got) in enumerate(zip_longest(rows, log.decode().splitlines()), 1):
        if want != got:
            raise ValueError(f"roundtrip.log line {i} expected {want!r}, got {got!r}")
    marker = f"PASS fec_roundtrip_tb frames={frames}"
    if (args.check/"simulation.log").read_text().splitlines().count(marker) != 1:
        raise ValueError(f"missing or duplicate {marker}")
    print(f"Verified {frames*BEATS} consecutive channel and output beats, "
          f"{950 if args.projected else 720} ps per clock, one injected capture fault")
    print("roundtrip.log sha256", sha256(log).hexdigest())


if __name__ == "__main__":
    main()
