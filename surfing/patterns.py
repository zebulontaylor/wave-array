#!/usr/bin/env python3
"""Choose launches that exercise every operand pattern at every data cell."""

from itertools import product
from graph import build, reference


def analog(name):
    """Five launches. The first four and the last four both flip every output."""
    if name == "tile":
        return [0, 0xffffffffffffffff, 0x0f010c09d8b3e8f3, 0xf0edbfc6ff9999ff, 0xffc0e0bfefababef]
    if name == "dot4":
        return [0, 0xffffffff, 0x0c09e8f3, 0xb7ce99ff, 0xfba4abef]
    raise ValueError("expected dot4 or tile")


def _masks(graph, vectors, mask):
    """Each bit of a Python integer represents one candidate launch."""
    wires = vectors[:]
    for node in graph["nodes"]:
        xs = [wires[i] for i in node["args"]]
        for pattern in product(range(2), repeat=len(xs)):
            hit = mask
            for x, value in zip(xs, pattern):
                hit &= x if value else ~x
            if not hit:
                raise ValueError(f"no witness for cell {node['id']} inputs {pattern}")
            yield hit
        if node["op"] == "sbuf":
            y, = xs
        elif node["op"] == "sand":
            y = xs[0] & xs[1]
        elif node["op"] == "sxor":
            y = xs[0] ^ xs[1]
        else:
            a, b, c = xs
            y = (a & b) | (b & c) | (a & c)
        wires.append(y)


def _candidates(name):
    # Bias half the pool toward large operands to exercise high carries.
    state = 0xd1b54a32d192ed03

    def draw():
        nonlocal state
        state ^= (state << 13) & 0xffffffffffffffff
        state ^= state >> 7
        state ^= (state << 17) & 0xffffffffffffffff
        return state & (0xffffffff if name == "dot4" else 0xffffffffffffffff)

    return [draw() for _ in range(1024)] + [draw() | draw() for _ in range(512)] + [
        draw() | draw() | draw() for _ in range(512)]


def _best(masks):
    # Sum the remaining pattern hits for every launch in parallel. A bit
    # in plane j contributes 2**j to that launch's score.
    planes = [0] * len(masks).bit_length()
    for carry in masks:
        i = 0
        while carry:
            planes[i], carry = planes[i] ^ carry, planes[i] & carry
            i += 1
    best = -1
    for bits in reversed(planes):
        if best & bits:
            best &= bits
    return (best & -best).bit_length() - 1


def directed(name):
    """Keep the analog prefix and greedily cover the remaining cell inputs."""
    graph = build(name)
    if name not in ("tile", "dot4"):
        return list(range(1 << len(graph["inputs"])))
    prefix = analog(name)
    pool = prefix + _candidates(name)
    vectors = [sum(((word >> i) & 1) << j for j, word in enumerate(pool)) for i in graph["inputs"]]
    masks = set(_masks(graph, vectors, (1 << len(pool)) - 1))
    used = (1 << len(prefix)) - 1
    remaining = [mask for mask in masks if not mask & used]
    while remaining:
        launch = _best(remaining)
        prefix.append(pool[launch])
        remaining = [mask for mask in remaining if not mask & (1 << launch)]
    return prefix


if __name__ == "__main__":
    for name in ("dot4", "tile"):
        words = directed(name)
        print(f"{name} {len(words)} launches")
        for word in words:
            print(hex(word), hex(reference(name, word)))
