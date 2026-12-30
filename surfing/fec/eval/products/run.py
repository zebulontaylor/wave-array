#!/usr/bin/env python3
"""Trace the first Forney lane on two saturated, correctable RS codewords."""

import argparse
from hashlib import sha256
from itertools import zip_longest
from pathlib import Path
from random import Random

from generate import generate
from eval.generate import generate as evaluation
from syndrome.generate import sources
from reference.rs544 import K, N, T, alpha, encode, mul, syndromes

BUILD = Path(__file__).resolve().parents[4] / "build/fec"
BEATS = N//8


def power(a, n):
    result = 1
    while n:
        if n & 1:
            result = mul(result, a)
        a = mul(a, a)
        n >>= 1
    return result


def pack(words):
    return sum(word << (10*i) for i, word in enumerate(words))


def scale(samples):
    """Recover the solver's arbitrary common scale using inversionless discrepancies."""
    c = [1] + [0]*T
    history = [0, 1] + [0]*(T-1)
    beta, degree = 1, 0
    for n in range(len(samples)):
        d = 0
        for j in range(min(n+1, T+1)):
            d ^= mul(c[j], samples[n-j])
        new = [mul(beta, x) ^ mul(d, y) for x, y in zip(c, history)]
        if d and 2*degree <= n:
            degree = n+1-degree
            beta, history = d, c
        history = [0] + history[:-1]
        c = new
    if not c[0] or degree != T:
        raise ValueError("unexpected solver scale or degree")
    return c[0]


def product(points, factor):
    coefficients = [factor]
    for x in points:
        coefficients = [p ^ mul(q, x) for p, q in zip(coefficients+[0], [0]+coefficients)]
    return coefficients


def key(errors, common):
    # Construct the key from error locations independently of the recurrence.
    points = [alpha(N-1-8*i) for i in range(T)]
    omega = [0]*T
    for j, error in enumerate(errors):
        for i, term in enumerate(product(points[:j] + points[j+1:], mul(common, error))):
            omega[i] ^= term
    return product(points, common), omega


def value(coeffs, x):
    v = 0
    for c in reversed(coeffs):
        v = mul(v, x) ^ c
    return v


def vectors():
    inputs, events = [], {}
    for seed in (2, 3):
        base = len(inputs)
        rng = Random(seed)
        clean = encode([rng.randrange(1024) for _ in range(K)])
        word = clean.copy()
        errors = [rng.randrange(1, 1024) for _ in range(T)]
        for j, e in enumerate(errors):
            word[8*j] ^= e
        inputs.extend(pack(word[i:i+8]) for i in range(0, N, 8))
        samples = syndromes(word)
        c, omega = key(errors, scale(samples))

        def event(edge, tag, data):
            events.setdefault(base+edge, {})[tag] = data

        event(70, "S", pack(samples))
        event(131, "C", pack(c))
        event(131, "O", pack(omega))
        for j in range(BEATS):
            x = alpha(8*j-(N-1))
            odd = value([a if i%2 else 0 for i,a in enumerate(c)], x)
            num = value(omega, x)
            root = int(value(c, x) == 0)
            mask = mul(power(odd, 1022), num)
            correction = pack(word[8*j+i] ^ clean[8*j+i] for i in range(8))
            if root != int(j<T) or correction != root*mask:
                raise ValueError("prescribed errors and Forney answers differ")

            event(j+134, "D", odd)
            event(j+134, "N", num)
            event(j+136, "P3", power(odd, 3))
            event(j+136, "P15", power(odd, 15))
            event(j+137, "D3", power(odd, 3))
            event(j+139, "P5", power(odd, 15))
            event(j+140, "D15", power(odd, 15))
            event(j+142, "P17", power(odd, 255))
            event(j+143, "D255", power(odd, 255))
            event(j+145, "M3", power(odd, 511))
            event(j+146, "D511", power(odd, 511))
            event(j+148, "M4", mask)
            event(j+149, "MAG", mask)
            event(j+149, "HIT", root)
            event(j+150, "FIX", correction)
            event(j+150, "COUNT", root)

    lines = [f"{tag} {edge} {data:075x}" for edge, row in sorted(events.items())
             for tag, data in sorted(row.items())]
    image = str(len(inputs)) + "\n" + "".join(f"{v:020x}\n" for v in inputs)
    return image, lines


def files(check):
    generate(BUILD / "products", check)
    evaluation(BUILD / "eval", check)
    image, records = vectors()
    targets = {"products/products.hex": image}
    targets.update({"syndrome/"+k: v for k,v in sources().items() if k in ("fec8x30.sv", "fec_stream.sv")})
    for name, content in targets.items():
        path = BUILD / name
        if check:
            if path.read_text() != content:
                raise SystemExit(f"stale or missing file {path}")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
    return records


def verify(log, records):
    actual = log.read_text().splitlines()
    for i,(got,expected) in enumerate(zip_longest(actual,records), 1):
        if got != expected:
            raise SystemExit(f"{log.name} line {i}: expected {expected}, got {got}")
    print("Verified two back-to-back 15-error words and", len(records), "lane and decoder records")
    print("products.log sha256", sha256(log.read_bytes()).hexdigest())


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--generate", action="store_true")
    mode.add_argument("--check", type=Path)
    args = p.parse_args()
    records = files(not args.generate)
    if args.check:
        verify(args.check / "products.log", records)
    else:
        print("Generated", BUILD / "products/products.hex")
