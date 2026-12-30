"""Deterministic full-word fixtures independent of the IEEE table download."""

from random import Random

from .rs544 import K, N, ORDER, T, encode, syndromes


def vectors():
    """Yield (name, clean, received, expected syndromes) without sharing mutable lists."""
    def case(name, data, changes=()):
        clean = encode(data)
        received = clean.copy()
        for index, delta in changes:
            received[index] ^= delta
        return name, clean, received, syndromes(received)

    yield case("zeros", [0] * K)
    yield case("ones", [ORDER] * K)
    yield case("impulse", [0] * (K - 1) + [1])
    yield case("ramp", range(K))
    for pos in (0, 7, 8, K - 1, K, N - 1):
        yield case(f"single_{pos}", range(K), [(pos, 1 << (pos % 10))])
    yield case("same_delta", range(K), [(0, ORDER), (N - 1, ORDER)])
    rng = Random(0x544514)
    for count in (0, 2, 7, T - 1, T, T + 1, 30):
        data = [rng.randrange(ORDER + 1) for _ in range(K)]
        changes = [(i, rng.randint(1, ORDER)) for i in rng.sample(range(N), count)]
        yield case(f"mixed_{count}", data, changes)
