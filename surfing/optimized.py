#!/usr/bin/env python3
"""Generate and prove alternative schedules for the surfing dot product and tile."""

from collections import Counter
import json

from graph import ARITY, Network, ROOT, WIDTHS, verilog
from prove import check_model, coefficients, demand, reference_terms

BUILD = ROOT / "build/surfing/optimized"
# Product gates for bit i of the row and j of the column fire at [i][j].
# Transposing in the off-diagonal quadrants gives each operand one row
# and one column of this table as its eight physical loads.
PRODUCT_LEVELS = (
    (5, 3, 4, 1),
    (3, 4, 2, 2),
    (4, 4, 2, 5),
    (4, 4, 5, 5),
)
# For an even column, use this many full adders before its half adder.
# Odd columns need only full adders.
DIRECT = (1, 0, 0, 5, 4, 0, 6, 0, 0, 0)
STAGGERED = (0, 0, 0, 10, 10, 8, 3, 0, 0, 0)
FUSED = (1, 0, 0, 11, 11, 0, 1, 0, 0, 0)
VARIANTS = ("staggered", "fanout", "fused")
PINS = ARITY | {"sxor3": 3}


class Scheduled(Network):
    def __init__(self, name, before_half):
        super().__init__(name)
        self.before_half = before_half

    def reduce(self, columns):
        result = []
        for weight, bits in enumerate(columns):
            half = self.before_half[weight] if len(bits) % 2 == 0 else None
            for index in range(len(bits) // 2):
                bits.sort(key=self.levels.__getitem__)
                count = 2 if index == half else 3
                demand(len(bits) >= count, f"missing operand in column {weight}")
                total, carry = self.add(bits[:count])
                bits[:count] = [total]
                columns[weight + 1].append(carry)
            bit, = bits
            result.append(bit)
        return result

    def stagger(self):
        products = [[] for _ in range(6)]
        columns = [[[] for _ in range(10)] for _ in range(4)]
        for r in range(2):
            for c in range(2):
                for k in range(4):
                    for i in range(4):
                        for j in range(4):
                            a = 16*r + 4*k + i
                            b = 32 + 16*c + 4*k + j
                            level = PRODUCT_LEVELS[i][j] if r == c else PRODUCT_LEVELS[j][i]
                            products[level].append((a, b, columns[2*r+c][i+j]))

        # A port either feeds a product now or drives a buffer for two
        # consumers at the next level. Every copy must reach a product.
        available = [[i, i] for i in self.inputs]
        for jobs in products[1:]:
            for a, b, col in jobs:
                col.append(self.gate("sand", available[a].pop(), available[b].pop()))
            available = [[self.gate("sbuf", x) for x in pins] for pins in available]
            available = [pins * 2 for pins in available]
        demand(not any(available), "unused input copies")
        return [bit for dot in columns for bit in self.reduce(dot)]


class Fused(Scheduled):
    def add(self, bits):
        if len(bits) == 2:
            return super().add(bits)
        level = max(self.levels[i] for i in bits)
        args = [self.pad(i, level) for i in bits]
        carry = self.gate("smaj", *args)
        total = len(self.levels)
        self.nodes.append(dict(id=total, op="sxor3", args=args, level=level + 1))
        self.levels.append(level + 1)
        return total, carry


def fanout_graph(name, fused):
    """Expose the last copy level as distinct outputs of a shared transmitter."""
    tile = name == "tile"
    net = Fused(name, FUSED) if fused else Scheduled(name, DIRECT)
    graph = net.finish(net.products(2 if tile else 1, 4, 4, 10))
    cut = 2 if tile else 1
    bit = list(graph["inputs"])
    roots = []
    for n in graph["nodes"]:
        if n["level"] > cut:
            break
        demand(n["op"] == "sbuf", "expected only copies before products")
        bit.append(bit[n["args"][0]])
        if n["level"] == cut:
            roots.append(n["id"])
    first = roots[0]
    nodes = [dict(id=n["id"] - first, op=n["op"], level=n["level"] - cut,
                  args=[x - first for x in n["args"]])
             for n in graph["nodes"] if n["level"] > cut]
    return dict(name=name, inputs=list(range(len(roots))), input_bits=[bit[i] for i in roots],
                nodes=nodes, depth=graph["depth"] - cut,
                outputs=[x - first for x in graph["outputs"]])


def build(name, variant="staggered"):
    if name not in ("dot4", "tile"):
        raise ValueError("expected dot4 or tile")
    if variant in ("fanout", "fused"):
        return fanout_graph(name, variant == "fused")
    if variant != "staggered":
        raise ValueError(f"unknown variant {variant}")
    # A single dot has no pair of transposed quadrants. Keep its regular tree.
    net = Scheduled(name, STAGGERED if name == "tile" else DIRECT)
    outputs = net.stagger() if name == "tile" else net.products(1, 4, 4, 10)
    return net.finish(outputs)


def bind_inputs(graph, *, proof=False):
    """Tie transmitter outputs to word bits and express parity as two XORs.

    The integer proof requires levelized edges and fanout two even for
    aliases. Expand each fused level into two proof levels and represent
    TX aliases as a tree of identities there. Neither the physical graph
    nor the settled SV includes these proof-only buffers.
    """
    if "input_bits" not in graph:
        return graph
    name = graph["name"]
    word = WIDTHS[name][0]
    pairs = 4 if name == "tile" else 2
    pins = graph["inputs"]
    demand(pins == list(range(word * pairs)), "bad physical input bank")
    demand(graph["input_bits"] == [p // pairs for p in pins], "bad TX grouping")
    loads = Counter(x for n in graph["nodes"] for x in n["args"])
    demand(all(loads[p] == 2 for p in pins), "each TX output must drive two pins")
    loads.update(graph["outputs"])
    net = Network(name)
    ids = ([q for i in net.inputs for q in net.copies(i, pairs * 2)[::2]]
           if proof else graph["input_bits"].copy())

    def gate(op, *ports):
        if proof:
            return net.gate(op, *ports)
        # The settled model can have unequal Boolean depths at a gate.
        level = max(net.levels[x] for x in ports) + 1
        i = len(net.levels)
        net.nodes.append(dict(id=i, op=op, args=list(ports), level=level))
        net.levels.append(level)
        return i

    fused = any(n["op"] == "sxor3" for n in graph["nodes"])
    levels = [0] * len(ids)
    for n in graph["nodes"]:
        i, op, args, level = (n[k] for k in ("id", "op", "args", "level"))
        demand(i == len(ids) and op in PINS and len(set(args)) == len(args) == PINS[op],
               "invalid physical cell")
        demand(level >= levels[-1] and all(0 <= a < i and levels[a] == level - 1 for a in args),
               "invalid physical level")
        demand(1 <= loads[i] <= 2, "invalid cell fanout")
        levels.append(level)
        ports = [ids[a] for a in args]
        if op == "sxor3":
            a, b, c = ports
            ports = [gate("sxor", a, b), gate("sbuf", c) if proof else c]
            op = "sxor"
        elif proof and fused:
            ports = [gate(op, *ports)]
            op = "sbuf"
        ids.append(gate(op, *ports))
    demand(levels[-1] == graph["depth"], "invalid physical depth")
    demand(all(0 <= x < len(ids) and levels[x] == levels[-1]
               for x in graph["outputs"]), "invalid physical endpoint")
    outputs = [ids[x] for x in graph["outputs"]]
    if proof:
        return net.finish(outputs)
    return dict(name=name, inputs=net.inputs, outputs=outputs, nodes=net.nodes,
                depth=max(net.levels))


def prove(graph):
    terms = coefficients(bind_inputs(graph, proof=True))
    demand(terms == reference_terms(graph["name"]), "wrong weighted products")
    logical = bind_inputs(graph)
    source = verilog(logical)
    check_model(logical, source)
    return source


if __name__ == "__main__":
    for variant in VARIANTS:
        dest = BUILD / variant
        dest.mkdir(parents=True, exist_ok=True)
        for name in ("dot4", "tile"):
            graph = build(name, variant)
            model = prove(graph)
            (dest / f"{name}.json").write_text(json.dumps(graph, separators=(",", ":")) + "\n")
            (dest / f"{name}.sv").write_text(model)
            nodes = graph["nodes"]
            widths = Counter(n["level"] for n in nodes)
            ops = Counter(n["op"] for n in nodes)
            print(f"{variant} {name} proved {len(nodes)} cells {dict(ops)}, "
                  f"level widths {list(widths.values())}")
