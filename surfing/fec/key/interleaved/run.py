"""Exercise interleaved key requests, stalls, phase alignment and reset cancellation."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from random import Random
import sys

HERE = Path(__file__).resolve().parent
BUILD = HERE.parents[3] / "build/fec/key4"
sys.path.insert(0, str(HERE.parents[1]))
from key.run import cases, normalized, check_row, pack


def fixture():
    rng = Random(0x4_544_514)
    rows, due = [], {}
    patterns = list(cases())
    next_ready = 0
    sequence = 0

    def reset():
        nonlocal next_ready
        next_ready = len(rows) + 1
        for edge in list(due):
            if edge >= len(rows):
                del due[edge]
        rows.append((1, 1, 0, rng.randrange(256), rng.getrandbits(300)))

    def idle_until(edge):
        while len(rows) < edge:
            rows.append((0, 0, int(len(rows) >= next_ready), rng.randrange(256), rng.getrandbits(300)))

    def request(s):
        nonlocal sequence, next_ready
        # A blocked source holds both the tag and the data until accepted.
        tag = (sequence*197 + 77) & 255
        sequence += 1
        value = pack(s)
        while len(rows) < next_ready:
            rows.append((0, 1, 0, tag, value))
        edge = len(rows)
        when = edge + 240
        if when in due:
            raise ValueError("overlapping key responses")
        due[when] = (tag, (when, *normalized(s)))
        rows.append((0, 1, 1, tag, value))
        next_ready = edge + 68
        return edge

    reset()
    for stop in (1, 4, 66, 135, 203, 237, 238, 239, 240, 241):
        first = len(rows)
        for j in range(4):
            if first + j*68 < first+stop:
                request(patterns[50+j])
        idle_until(first+stop)
        reset()
    # Consecutive accepts at the 68-clock limit would all alias one
    # physical phase without the rotating dispatch rule.
    for i, s in enumerate(patterns):
        edge = request(s)
        if i >= 120:
            idle_until(edge + rng.randrange(68, 117))
    idle_until(len(rows) + 320)
    body = f"{len(rows)} {len(due)}\n"
    body += "".join(f"{r} {v} {ready} {tag:02x} {s:075x}\n" for r,v,ready,tag,s in rows)
    return body, list(due.values()), sequence - len(due)


def verify(lines, expected):
    if len(lines) != len(expected):
        raise ValueError(f"expected {len(expected)} responses, got {len(lines)}")
    for i,(line, (tag, want)) in enumerate(zip(lines, expected), 1):
        seen, fields = line.split(maxsplit=1)
        if int(seen, 16) != tag:
            raise ValueError(f"key4.log line {i}, expected tag {tag:02x}, got {seen}")
        check_row(fields, want)


def main():
    parser = ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--generate", action="store_true")
    mode.add_argument("--check", type=Path)
    args = parser.parse_args()
    body, expected, canceled = fixture()
    image = BUILD / "key4.hex"
    if args.generate:
        BUILD.mkdir(exist_ok=True, parents=True)
        image.write_text(body)
        print("Generated", image, "with", len(expected), "expected keys")
    else:
        if image.read_bytes() != body.encode():
            raise ValueError(f"modified stimulus {image}")
        copy = args.check / "key4.hex"
        if copy.exists() and copy.read_bytes() != body.encode():
            raise ValueError(f"returned stimulus differs at {copy}")
        log = args.check / "key4.log"
        verify(log.read_text().splitlines(), expected)
        print(f"Verified {len(expected)} tagged keys at n+240, including {canceled} canceled requests")
        print("key4.log sha256", sha256(log.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
