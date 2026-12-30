"""Drive back-to-back words, bounded-distance failures, resets and output stalls."""

import argparse
from collections import deque
from dataclasses import dataclass
from hashlib import sha256
from itertools import zip_longest
from pathlib import Path
from random import Random
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BUILD = ROOT / "build/fec/rx"
sys.path.insert(0, str(HERE.parent))
from reference.rs544 import K, N, T, alpha, encode, mul, syndromes

BEATS = N // 8


def pack(values):
    return [sum(x << (10*j) for j, x in enumerate(values[i:i+8])) for i in range(0, N, 8)]


@dataclass
class Frame:
    received: list[int]
    decoded: list[int]
    corrected: int = 0
    failed: bool = False
    fault: int = 0


def frames(pulses):
    rng = Random(0x544514)

    def corrupt(locations, same=False):
        clean = encode([rng.getrandbits(10) for _ in range(K)])
        received = clean.copy()
        for pos in locations:
            received[pos] ^= 1023 if same else rng.randrange(1, 1024)
        return Frame(received, clean, len(locations))

    yield Frame([0]*N, [0]*N)
    for n in range(T+1):
        yield corrupt(rng.sample(range(N), n))
    for position in (0, 7, 8, K-1, K, N-1):
        yield corrupt([position])
    yield corrupt([0, N-1], same=True)
    yield corrupt(range(K-7, K+8), same=True)
    yield corrupt(range(N-T, N))
    if not pulses:
        # Walk all 544 positions with a burst of up to 15 at a time.
        for start in range(0, N, T):
            yield corrupt(range(start, min(start+T, N)))

    # Choose errors with S0..S14 zero and S15 nonzero. No set of <=15
    # distinct positions with nonzero magnitudes can meet those constraints.
    points = [alpha(i) for i in range(T+1)]
    received = [0]*N
    for i, x in enumerate(points):
        denom = 1
        for y in points:
            if x != y:
                denom = mul(denom, x ^ y)
        received[N-1-i] = next(j for j in range(1, 1024) if mul(j, denom) == 1)
    if syndromes(received)[:T+1] != [0]*T+[1]:
        raise ValueError("bad degree-overflow fixture")
    yield Frame(received, received, failed=True)

    # A virtual error at z^544 has no root in the shortened search interval.
    rem = encode([1] + [0]*(K-1))[K:]
    reduced = encode([0]*(K-1) + [rem[0]])[K:]
    received = [0]*K + [a ^ b for a, b in zip(rem[1:]+[0], reduced)]
    if syndromes(received) != [alpha(N*j) for j in range(N-K)]:
        raise ValueError("bad shortened-root fixture")
    yield Frame(received, received, failed=True)

    # From the zero codeword, 16 changes can put a word within 15 changes
    # of its neighbor. The bounded-distance decoder returns that neighbor.
    neighbor = encode([0]*(K-1) + [1])
    if sum(x != 0 for x in neighbor) != 2*T+1:
        raise ValueError("expected a minimum-weight neighbor")
    received = neighbor[:-T] + [0]*T
    yield Frame(received, neighbor, T)

    for fault in (1, 2, 3):
        clean = corrupt([]).decoded
        yield Frame(clean, clean, failed=True, fault=fault)


def schedule(words, latency, *, limit=None, stalls=False):
    """Model complete output words, starting latency clocks after the first beat.

    The sample just before a rising edge sees the preceding edge's outputs.
    Input gaps postpone the deadline because only accepted beats count.
    """
    rng = Random(0x68)
    queued = deque()
    faults = {}
    incoming = [pack(w.received) for w in words]
    outgoing = [pack(w.decoded) for w in words]
    i = sent = seen = cycle = 0
    held = False
    stalled = released = 0
    while (i < len(words) or queued) and (limit is None or cycle < limit):
        ready = not (limit or (stalls and (cycle < 520 or rng.randrange(5) == 0)))
        answer = 0
        if queued and queued[0][0] <= cycle:
            _, j = queued[0]
            word = words[j]
            last = seen == BEATS-1
            status = (1 << 6) | (word.failed << 5) | (word.corrected << 1) | last
            answer = status << 80 | outgoing[j][seen]
            if ready:
                if last:
                    released += len(queued) == 5
                    queued.popleft()
                    seen = 0
                else:
                    seen += 1
        in_ready = len(queued) < 5
        valid = i < len(words) and (held or not stalls or rng.randrange(10) != 0)
        data = incoming[i][sent] if valid else rng.getrandbits(80)
        inject = faults.pop(cycle, 0)
        stimulus = (valid << 83) | (ready << 82) | (inject << 80) | data
        yield stimulus, (in_ready << 87) | answer
        held = valid and not in_ready
        stalled += held
        if valid and in_ready:
            sent += 1
            if sent == BEATS:
                queued.append((cycle + latency - BEATS + 2, i))
                if words[i].fault:
                    # Corrupt the final beat for the residual check and earlier
                    # beats for the root counter and evaluator failure latch.
                    offset = (0, 67, 0, 33)[words[i].fault]
                    first_delta = 83 if latency == 221 else 85
                    faults[cycle + first_delta + offset] = words[i].fault
                i += 1
                sent = 0
        cycle += 1
        if cycle > 10000:
            raise ValueError("decoder model failed to drain")
    if limit is None:
        if faults or held or (stalls and not (stalled and released)):
            raise ValueError("missing fault or full-queue exercise")
        if not stalls and (cycle != len(words)*BEATS + latency + 1 or stalled):
            raise ValueError("unexpected bubble in continuous schedule")


RESET = (1 << 84 | 1 << 83, 0)
IDLE = (1 << 82, 1 << 87)


def trial(words, latency, stress):
    yield RESET
    # Interrupt a partial word, key solve, correction, and stalled output.
    for length in (67, 109, 200, 355):
        yield from schedule(words[1:8], latency, limit=length)
        yield RESET
    yield from schedule(words, latency)
    yield from schedule(stress, latency, stalls=True)
    for _ in range(latency + BEATS):
        yield IDLE


def fixture(pulses):
    words = list(frames(pulses))
    stress = words[-10:] + words[:5]
    latency = 224 if pulses else 221
    rows = list(zip_longest(trial(words, latency, stress), trial(words, 224, stress),
                            fillvalue=IDLE))
    inputs = [str(len(rows))]
    records = []
    for cycle, ((sw, wave), (sp, pipe)) in enumerate(rows):
        inputs.append(f"{sw:022x} {sp:022x} {wave:022x} {pipe:022x}")
        records.append(f"{cycle} {wave:022x} {pipe:022x}")
    config = ("package fec_rx_config;\n"
              f"    localparam integer LATENCY = {2 if pulses else 1};\nendpackage\n")
    return {"config.sv": config, "rx.hex": "\n".join(inputs)+"\n"}, records, len(words), len(stress)


def check(records, path):
    for i, (expected, got) in enumerate(zip_longest(records, path.read_text().splitlines())):
        if expected != got:
            raise ValueError(f"rx.log cycle {i} expected {expected!r}, got {got!r}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    modes = ap.add_mutually_exclusive_group(required=True)
    modes.add_argument("--generate", action="store_true")
    modes.add_argument("--check", type=Path)
    ap.add_argument("--pulses", action="store_true")
    args = ap.parse_args()
    scripts = ["syndrome/generate.py", "eval/generate.py"]
    if args.pulses:
        scripts.append("pulses/register.py")
    for script in scripts:
        command = [sys.executable, "-B", str(HERE.parent / script)]
        subprocess.run(command + (["--check"] if args.check else []), cwd=ROOT, check=True)
    files, records, continuous, stress = fixture(args.pulses)
    if args.generate:
        BUILD.mkdir(parents=True, exist_ok=True)
        for name, body in files.items():
            path = BUILD/name
            if path.is_symlink():
                raise ValueError(f"linked decoder input {name}")
            path.write_text(body)
    else:
        for name, body in files.items():
            if (args.check/name).read_bytes() != body.encode():
                raise ValueError(f"changed decoder input {name}")
        check(records, args.check/"rx.log")
        marker = f"PASS fec_rx_tb frames={continuous+stress}"
        if (args.check/"simulation.log").read_text().splitlines().count(marker) != 1:
            raise ValueError(f"missing or duplicate {marker}")
        print("rx.log sha256", sha256((args.check/"rx.log").read_bytes()).hexdigest())
    print(f"RX {len(records)} clocks per decoder, {continuous} consecutive codewords, "
          f"{stress} with stalls")


if __name__ == "__main__":
    main()
