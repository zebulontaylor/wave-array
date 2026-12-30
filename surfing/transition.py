#!/usr/bin/env python3
"""Measure adjacent launches at every surfing data cell and generate a covering stream."""

from collections import defaultdict
from functools import cache
import json
import sys

import graph
import optimized
import patterns


def _spread(word):
    """Put the same pair of 16-bit vectors on all four dots."""
    return ((word & 0xffff) | (word >> 16) << 32) * 0x10001


def witnesses(name):
    """Packed pairs selected for concurrent SXOR3 input changes. A is bit zero."""
    pairs = {
        "7_to_3": [0x3fffdfff, 0xb6df36fb],
        "c_flips_b_holds": [0xff7fbd6c, 0x3a34142d],
        "7_to_2": [0xffffffff, 0xe6d6a6fa],
    }
    if name == "tile":
        return {key: [_spread(w) for w in pair] for key, pair in pairs.items()}
    if name != "dot4":
        raise ValueError("expected dot4 or tile")
    return pairs


def _planes(words, width):
    if not words or any(type(w) is not int or w < 0 or w.bit_length() > width for w in words):
        raise ValueError("expected nonempty stream of packed unsigned words")
    return [int("".join("01"[w >> j & 1] for w in reversed(words)), 2) for j in range(width)]


def _states(g, words):
    """Yield bit sets of launches that reached each operand tuple in a cell."""
    width = graph.WIDTHS[g["name"]][0]
    source = _planes(words, width)
    wire = [source[i] for i in g.get("input_bits", g["inputs"])]
    all_words = (1 << len(words)) - 1
    for gate in g["nodes"]:
        if gate["id"] != len(wire):
            raise ValueError("expected consecutive physical cell IDs")
        args = [wire[i] for i in gate["args"]]
        masks = [all_words]
        for bit in args:
            masks = [m & ~bit for m in masks] + [m & bit for m in masks]
        yield gate, masks
        op = gate["op"]
        if op == "sbuf":
            y, = args
        elif op == "sand":
            y = args[0] & args[1]
        elif op == "sxor":
            y = args[0] ^ args[1]
        elif op == "sxor3":
            y = args[0] ^ args[1] ^ args[2]
        elif op == "smaj":
            a, b, c = args
            y = (a & b) | (b & c) | (a & c)
        else:
            raise ValueError(f"unsupported cell {op}")
        wire.append(y)


def histories(g, words):
    """Bit prev*2**arity + curr marks a consecutive pair at this cell."""
    result = {}
    for gate, masks in _states(g, words):
        seen = 0
        for old, previous in enumerate(masks):
            # Shift the old launches forward without wrapping the last
            # launch into the first. Adjacent repeats count as transitions.
            aligned = previous << 1
            for new, current in enumerate(masks):
                if aligned & current:
                    seen |= 1 << (len(masks) * old + new)
        result[gate["id"]] = seen
    return result


def summarize(g, words, *, details=False):
    """Count distinct cell/operand pairs, optionally returning untested pairs by ID."""
    seen = histories(g, words)
    risk = sum(1 << (8*a+b) for a in range(8) for b in range(8) if (a ^ b) & 6 == 4)
    missing = {}
    slots = covered = incomplete = xor3 = flips = exact = 0
    for gate in g["nodes"]:
        hits = seen[gate["id"]]
        states = 1 << len(gate["args"])
        total = states * states
        if hits.bit_count() < total:
            incomplete += 1
            if details:
                missing[str(gate["id"])] = [list(divmod(i, states)) for i in range(total)
                                             if not (hits >> i) & 1]
        slots += total
        covered += hits.bit_count()
        if gate["op"] == "sxor3":
            xor3 += 1
            flips += (hits & risk).bit_count()
            exact += (hits >> (8 * 7 + 3)) & 1
    result = dict(launches=len(words), cells=len(g["nodes"]), incomplete_cells=incomplete,
                  covered=covered, total=slots)
    if xor3:
        result["sxor3"] = dict(cells=xor3, seven_to_three=exact,
                               c_flips_b_holds=flips, total=16*xor3)
    if details:
        result["missing"] = missing
    return result


def _targets(pool):
    """Group identical operand masks across cells and variants."""
    targets = defaultdict(set)
    wide = [_spread(word) for word in pool]
    for g in (graph.build("dot4"), optimized.build("dot4", "fanout"),
              optimized.build("dot4", "fused"), optimized.build("tile", "staggered")):
        for gate, masks in _states(g, wide if g["name"] == "tile" else pool):
            if 0 in masks:
                raise ValueError(f"pool misses an operand tuple at {gate['id']}")
            for mask in masks:
                targets[mask].update(masks)
    return targets


@cache
def _packed():
    prefix = [w for pair in witnesses("dot4").values() for w in pair]
    # The extra launch drives all three inputs of staggered node 1734 high.
    pool = prefix + [0x59d1f73f] + patterns._candidates("dot4")
    targets = _targets(pool)
    picks = [0, 1]
    while True:
        prior = 1 << picks[-2]
        last = 1 << picks[-1]
        for source in list(targets):
            if source & prior:
                targets[source] = {dest for dest in targets[source] if not dest & last}
                if not targets[source]:
                    del targets[source]
        if len(picks) < len(prefix):
            picks.append(len(picks))
            continue
        if not targets:
            return tuple(pool[i] for i in picks)
        # Prefer a successor that covers the most outstanding transitions.
        # If this word is exhausted, choose the busiest remaining predecessor.
        masks = [m for source, missing in targets.items() if source & last for m in missing]
        if not masks:
            masks = [source for source, missing in targets.items() for _ in missing]
        picks.append(patterns._best(masks))


def burst(name):
    """Cover ordered operand pairs for all four arithmetic implementations."""
    if name == "dot4":
        return list(_packed())
    if name == "tile":
        return [_spread(word) for word in _packed()]
    raise ValueError("expected dot4 or tile")


def compare(*, details=False):
    """Apply the same three streams to each graph, including shared transmitters."""
    sys.path.insert(0, str(graph.ROOT.parent / "wave-eda"))
    try:
        from surfing.native import words
    finally:
        sys.path.pop(0)
    result = {}
    for name in ("dot4", "tile"):
        regular = graph.build(name)
        streams = dict(directed=patterns.directed(name), native=words(regular, 10240),
                       burst=burst(name))
        counts = {}
        for variant in ("regular", *optimized.VARIANTS):
            g = regular if variant == "regular" else optimized.build(name, variant)
            counts[variant] = {key: summarize(g, seq, details=details)
                               for key, seq in streams.items()}
            if counts[variant]["burst"]["incomplete_cells"]:
                raise ValueError(f"incomplete coverage for {name} {variant}")
        result[name] = dict(words=streams["burst"], witnesses=witnesses(name), cases=counts)
    return result


if __name__ == "__main__":
    report = compare(details=True)
    dest = graph.ROOT / "build/surfing/transition.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(report, separators=(",", ":")) + "\n")
    print("Design         Directed  Native  Burst  Total")
    for name, info in report.items():
        for variant, cases in info["cases"].items():
            values = [row["covered"] for row in cases.values()]
            print(f"{name+' '+variant:<16} {values[0]:6} {values[1]:7} {values[2]:6} "
                  f"{cases['burst']['total']:6}")
    print(dest)
