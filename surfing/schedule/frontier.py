#!/usr/bin/env python3
"""Find the least relay and half-adder cost of an aligned surfing dot product."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import accumulate
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import optimized
from levels import levels
from prove import demand

PRODUCTS = (4, 8, 12, 16, 12, 8, 4, 0, 0, 0)
OUTPUTS = len(PRODUCTS)
FULL = sum(PRODUCTS) - OUTPUTS
WEIGHT = sum(n << i for i, n in enumerate(PRODUCTS))
# Replacing two inputs by a sum and carry increases the sum of column
# weights by 2**column. A full adder or a relay leaves that sum unchanged.
HALF_BUDGET = (1 << OUTPUTS) - 1 - WEIGHT


@dataclass(frozen=True)
class Plan:
    cost: int
    # For each column, list the numbers of full and half adders at each step.
    columns: tuple = ()


def extend(count, incoming, limit, scale, price):
    """Enumerate work-conserving schedules in one weight column."""
    def visit(n, step, sent, cost, ops):
        if step >= len(incoming) and n <= 1:
            if n == 1:
                yield cost, ops
            return
        # Even full adders alone must emit at least this many more carries.
        if sent + (n + sum(incoming[step:])) // 2 > limit:
            return
        arriving = incoming[step] if step < len(incoming) else 0
        for full in range(n // 3, -1, -1):
            left = n - 3 * full
            # If three bits remain, the next operation can always move here.
            for half in range(max(0, (left - 1) // 2), left // 2 + 1):
                if n == 2 and not half and step >= len(incoming):
                    continue  # The last pair must eventually use a half adder.
                remaining = n - 2 * full - half
                yield from visit(remaining + arriving, step + 1, sent + full + half,
                                 cost + scale * (step + 1) * full + price * half,
                                 ops + ((full, half),))

    yield from visit(count, 0, 0, 0, ())


def frontier(options):
    """Earlier carries can always wait to reproduce a later schedule."""
    kept = defaultdict(list)
    for outgoing, plan in sorted(options.items(),
                                 key=lambda item: (item[1].cost, tuple(-x for x in item[0]))):
        prefix = tuple(accumulate(outgoing))
        same_total = kept[sum(outgoing)]
        if any(len(prev) <= len(prefix) and all(a >= b for a, b in zip(prev, prefix))
               for prev in same_total):
            continue
        same_total.append(prefix)
        yield outgoing, plan


def best(scale, price):
    """Minimize scale times the sum of full-adder input levels plus price per half."""
    states = {(): Plan(0)}
    prefix = 0
    for weight, count in enumerate(PRODUCTS):
        prefix += count << weight
        # The completed output bits use 2**(weight+1)-1 weight. Even
        # spending the entire half-adder budget here cannot exceed this cap.
        limit = ((prefix + HALF_BUDGET + 1) >> (weight + 1)) - 1
        options = {}
        for incoming, plan in states.items():
            for cost, ops in extend(count, incoming, limit, scale, price):
                outgoing = tuple(f + h for f, h in ops)
                total = plan.cost + cost
                if outgoing not in options or options[outgoing].cost > total:
                    options[outgoing] = Plan(total, plan.columns + (ops,))
        states = dict(frontier(options))
    return min(states.values(), key=lambda plan: plan.cost)


def earliest():
    """Lower bounds on when the last arithmetic bit of each column can arrive."""
    carries = 0
    level = 1
    arrivals = []
    for count in PRODUCTS:
        # Each adder removes at most two same-weight wires. At least two
        # arrivals force another operation after the final incoming carry.
        population = count + carries
        if population >= 2:
            level += 1
        # Even a tree of triples needs two steps for the four low products.
        while 3 ** (level - 1) < population:
            level += 1
        arrivals.append(level)
        carries = population // 2
    return tuple(arrivals)


def realize(plan):
    """Apply the per-column plan to the original 256 products and TX pin map."""
    base = optimized.build("tile", "fused")
    net = optimized.Fused("tile", ())
    net.inputs = base["inputs"]
    net.levels = [0] * len(net.inputs)
    columns = [[[] for _ in PRODUCTS] for _ in range(4)]
    for node in base["nodes"]:
        if node["level"] != 1:
            break
        a, b = (base["input_bits"][pin] for pin in node["args"])
        dot = 2 * (a // 16) + (b - 32) // 16
        columns[dot][a % 4 + b % 4].append(net.gate("sand", *node["args"]))

    outputs = []
    for dot in columns:
        for col, (bits, steps) in enumerate(zip(dot, plan.columns, strict=True)):
            for level, (full, half) in enumerate(steps, 1):
                bits.sort(key=net.levels.__getitem__)
                for size in [3] * full + [2] * half:
                    demand(len(bits) >= size, "too few operands")
                    demand(net.levels[bits[size - 1]] <= level, "operand not ready")
                    args = [net.pad(x, level) for x in bits[:size]]
                    total, carry = net.add(args)
                    del bits[:size]
                    bits.append(total)
                    dot[col + 1].append(carry)
            bit, = bits
            outputs.append(bit)
    graph = net.finish(outputs)
    graph["input_bits"] = base["input_bits"]
    return graph


def terminal_levels(graph):
    nodes = {n["id"]: n for n in graph["nodes"]}
    for bit in graph["outputs"]:
        while nodes[bit]["op"] == "sbuf":
            bit, = nodes[bit]["args"]
        yield nodes[bit]["level"]


def check():
    # One half costs one relay. Separately, prioritize relays and use the
    # number of half adders as the tie-breaker (at most HALF_BUDGET).
    balanced = best(1, -1)
    scale = HALF_BUDGET + 1
    pure = best(scale, 1 - 2 * scale)
    cost, halves = divmod(pure.cost, scale)
    first = earliest()
    for label, graph in (("fused", optimized.build("tile", "fused")),
                         ("fewest relays", realize(pure))):
        optimized.prove(graph)
        counts = Counter(n["op"] for n in graph["nodes"])
        demand(all(len(bank) <= 4 * 64 for bank in levels(graph, by_output=True)),
               "timing spine capacity exceeded")
        demand(tuple(terminal_levels(graph)) == first * 4, "late output")
        demand(graph["depth"] == max(first), "extra stages")
        demand(counts["smaj"] == counts["sxor3"] == 4 * FULL, "full-adder count")
        demand(counts["sand"] == 256 + counts["sxor"], "product count")
        constant = OUTPUTS * max(first) - sum(PRODUCTS) - 2 * FULL
        if label == "fused":
            demand(counts["sxor"] == 4 * HALF_BUDGET.bit_count(), "half-adder count")
            demand(counts["sbuf"] + counts["sxor"] == 4 * (constant + balanced.cost),
                   "fused graph misses area bound")
        else:
            demand(counts["sbuf"] == 4 * (constant + cost), "relay bound not reached")
            demand(counts["sxor"] == 4 * halves, "tie-break bound not reached")
        print(f"{label}: {counts['sbuf']} relays, {counts['sxor']} half adders, "
              f"{len(graph['nodes'])} cells, {graph['depth']} stages")
    print("First possible output levels:", *first)
    for cut in range(max(first) - min(first) + 1):
        fixed = sum(max(max(first) - cut, t) for t in first) - sum(PRODUCTS) - 2 * FULL
        minimum = 4 * (fixed + balanced.cost - HALF_BUDGET.bit_count())
        print(f"cut {cut}: {minimum} relays with six halves/dot, "
              f"{4 * (fixed + cost)} with {halves} halves/dot")


if __name__ == "__main__":
    check()
