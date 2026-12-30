"""Generate syndrome requests and check timed, scaled RTL key equation results."""

import argparse
from hashlib import sha256
from pathlib import Path
from random import Random
import sys

HERE = Path(__file__).resolve().parent
BUILD = HERE.parents[2] / "build/fec/key"
sys.path.insert(0, str(HERE.parent))
from reference.rs544 import K, N, NSYM, ORDER, T, alpha, encode, mul, syndromes


def inverse(a):
    if not a:
        raise ZeroDivisionError("zero discrepancy scale")
    result = 1
    for bit in bin(ORDER - 1)[2:]:
        result = mul(result, result)
        if bit == "1":
            result = mul(result, a)
    return result


def normalized(s):
    """Full-length Berlekamp-Massey with division and explicit convolution."""
    c = [1] + [0]*NSYM
    b = c.copy()
    degree, shift, previous = 0, 1, 1
    for n, sample in enumerate(s):
        d = sample
        for j in range(1, degree+1):
            d ^= mul(c[j], s[n-j])
        if not d:
            shift += 1
            continue
        factor = mul(d, inverse(previous))
        saved = c.copy()
        for j in range(shift, NSYM+1):
            c[j] ^= mul(factor, b[j-shift])
        if 2*degree <= n:
            degree = n + 1 - degree
            previous, b, shift = d, saved, 1
        else:
            shift += 1

    omega = [0]*NSYM
    for i in range(NSYM):
        for j in range(i+1):
            omega[i] ^= mul(c[j], s[i-j])
    if any(omega[degree:]) or any(c[degree+1:]):
        raise ValueError("oracle violates the key equation")
    return degree, c[:T+1], omega[:T]


def product(points):
    c = [1]
    for x in points:
        c = [a ^ mul(x,b) for a,b in zip(c+[0], [0]+c)]
    return c


def exact_errors(changes):
    """Use error positions and magnitudes directly, without solving a recurrence."""
    points = [alpha(N-1-pos) for pos, _ in changes]
    if len(set(points)) != len(changes) or len(points) > T:
        raise ValueError("expected distinct errors within the correction radius")
    omega = [0]*T
    for i, (_, e) in enumerate(changes):
        for j, a in enumerate(product(points[:i] + points[i+1:])):
            omega[j] ^= mul(e, a)
    return len(points), product(points) + [0]*(T-len(points)), omega


def response(changes):
    s = [0]*NSYM
    for pos, e in changes:
        for j in range(NSYM):
            s[j] ^= mul(e, alpha(j*(N-1-pos)))
    return s


def cases():
    rng = Random(0xB0544514)

    def injected(changes, *, check_word=False):
        s = response(changes)
        if check_word:
            word = encode(range(K))
            for pos, e in changes:
                word[pos] ^= e
            if s != syndromes(word):
                raise ValueError("syndrome construction mismatch")
        if len(changes) <= T and normalized(s) != exact_errors(changes):
            raise ValueError("direct error factors disagree with normalized key equation")
        return s

    yield injected([], check_word=True)
    yield injected([(0, 1023), (543, 1023)], check_word=True)
    for pos in (0, 7, 8, 513, 514, 543):
        yield injected([(pos, 513)], check_word=True)
    for k in range(1, T+2):
        for trial in range(5):
            yield injected([(pos, rng.randint(1, ORDER)) for pos in rng.sample(range(N), k)],
                           check_word=trial == 0)

    # Cover every transmitted position and every nonzero error magnitude.
    for start in range(ORDER, 0, -T):
        yield injected([(n % N, n) for n in range(start, max(start-T, 0), -1)])

    # Sixteen errors from zero and fifteen from a different valid codeword
    # have identical syndromes. No decoder can infer which word was sent.
    diff = encode([0]*(K-1) + [1])
    support = [(i,x) for i,x in enumerate(diff) if x]
    if len(support) != 31 or response(support[:16]) != response(support[16:]):
        raise ValueError("bad ambiguity witness")
    yield injected(support[16:], check_word=True)

    # Single nonzero samples force every linear complexity from 1 to 30.
    for i in range(NSYM):
        yield [0]*i + [0x155] + [0]*(NSYM-1-i)
    for _ in range(32):
        yield [rng.randint(0, ORDER) for _ in range(NSYM)]


def pack(values):
    return sum(v << (10*i) for i,v in enumerate(values))


def fixture():
    rng = Random(0x61_68)
    rows, expected = [], []

    def idle(count):
        rows.extend((0, 0, rng.getrandbits(300)) for _ in range(count))

    def reset():
        rows.append((1, 1, rng.getrandbits(300)))

    reset()
    for edge in (1, 2, 30, 59, 60):
        rows.append((0, 1, rng.getrandbits(300)))
        idle(edge-1)
        reset()

    for i,s in enumerate(cases()):
        expected.append((len(rows)+60, *normalized(s)))
        rows.append((0, 1, pack(s)))
        # Change every input during service. The first burst uses the
        # minimum legal spacing, the second uses the word cadence.
        spacing = 61 if i < 40 else 68 if i < 160 else rng.randrange(68, 101)
        idle(spacing-1)
    idle(71)
    body = f"{len(rows)} {len(expected)}\n"
    body += "".join(f"{r} {v} {s:075x}\n" for r, v, s in rows)
    return body, expected


def check_row(line, expected):
    edge, level, c, omega = expected
    when, failed, degree, loc, ev = line.split()
    if (int(when), int(failed), int(degree)) != (edge, int(level > T), level):
        raise ValueError(f"expected edge {edge}, failed {int(level>T)}, degree {level}")
    if level > T:
        return
    scale = int(loc, 16) & ORDER
    if not scale or int(loc, 16) != pack(mul(x, scale) for x in c):
        raise ValueError(f"bad locator at edge {edge}")
    if int(ev, 16) != pack(mul(x, scale) for x in omega):
        raise ValueError(f"bad evaluator at edge {edge}")


def verify(path, expected):
    lines = path.read_text().splitlines()
    if len(lines) != len(expected):
        raise ValueError(f"{path} expected {len(expected)} rows, got {len(lines)}")
    for index, (line, want) in enumerate(zip(lines, expected), 1):
        try:
            check_row(line, want)
        except ValueError as e:
            raise ValueError(f"{path} line {index} got {line!r}, {e}") from e
    overflow = sum(deg > T for _, deg, _, _ in expected)
    print(f"Verified {len(lines)} keys including {overflow} overflow results and 5 canceled requests")
    print("key.log sha256", sha256(path.read_bytes()).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--generate", action="store_true")
    mode.add_argument("--check", type=Path)
    args = parser.parse_args()
    body, expected = fixture()
    image = BUILD / "key.hex"
    if args.generate:
        BUILD.mkdir(exist_ok=True, parents=True)
        image.write_text(body)
        print("Generated", image, "with", len(expected), "expected keys")
    else:
        if image.read_bytes() != body.encode():
            raise ValueError(f"modified stimulus {image}")
        copy = args.check / "key.hex"
        if copy.exists() and copy.read_bytes() != body.encode():
            raise ValueError(f"returned stimulus differs at {copy}")
        verify(args.check / "key.log", expected)


if __name__ == "__main__":
    main()
