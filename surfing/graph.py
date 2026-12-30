#!/usr/bin/env python3
"""Generate dual-rail pulse networks for the unsigned dot product and tile."""

from collections import Counter
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WIDTHS = {"fa": (3, 2), "add2": (4, 3), "mul2": (4, 4), "dot4": (32, 10), "tile": (64, 40)}
ARITY = {"sbuf": 1, "sand": 2, "sxor": 2, "smaj": 3}


def reference(name, word):
    """Return the unsigned packed result. Row inputs occupy the low half."""
    if not 0 <= word < 1 << WIDTHS[name][0]:
        raise ValueError("input outside packed range")
    if name == "fa":
        return word.bit_count()
    if name == "add2":
        return (word & 3) + (word >> 2)
    if name == "mul2":
        return (word & 3) * (word >> 2)

    def lane(vector, k):
        return (word >> (16 * vector + 4 * k)) & 15

    size = 2 if name == "tile" else 1
    result = 0
    for r in range(size):
        for c in range(size):
            dot = sum(lane(r, k) * lane(size + c, k) for k in range(4))
            result |= dot << (10 * (r * size + c))
    return result


class Network:
    def __init__(self, name):
        self.name = name
        self.inputs = list(range(WIDTHS[name][0]))
        self.levels = [0] * len(self.inputs)
        self.nodes = []

    def gate(self, op, *args):
        node = len(self.levels)
        level = self.levels[args[0]] + 1
        if len(args) != ARITY[op] or any(self.levels[a] != level - 1 for a in args):
            raise ValueError(f"invalid {op} inputs at {node}")
        self.nodes.append(dict(id=node, op=op, args=list(args), level=level))
        self.levels.append(level)
        return node

    def pad(self, bit, level):
        while self.levels[bit] < level:
            bit = self.gate("sbuf", bit)
        return bit

    def copies(self, bit, uses):
        # Two consumers can share one driver. A full binary tree of copies
        # supplies the four or eight partial products using each operand bit.
        if uses == 2:
            return [bit, bit]
        left = self.copies(self.gate("sbuf", bit), uses // 2)
        right = self.copies(self.gate("sbuf", bit), uses // 2)
        return left + right

    def add(self, bits):
        level = max(self.levels[x] for x in bits)
        aligned = [self.pad(x, level) for x in bits]
        a, b = aligned[:2]
        pair = self.gate("sxor", a, b)
        if len(bits) == 2:
            return pair, self.gate("sand", a, b)
        c = aligned[2]
        carry = self.gate("smaj", a, b, c)
        return self.gate("sxor", pair, self.gate("sbuf", c)), carry

    def reduce(self, columns):
        # Merge the earliest arrivals in each column. An even count
        # needs one half adder. Each full adder reduces the count by two.
        result = []
        for weight, bits in enumerate(columns):
            while len(bits) > 1:
                bits.sort(key=self.levels.__getitem__)
                count = 3 if len(bits) % 2 else 2
                total, carry = self.add(bits[:count])
                bits[:count] = [total]
                columns[weight + 1].append(carry)
            result.append(bits[0])
        return result

    def products(self, size, lanes, width, out_width):
        drivers = [iter(self.copies(x, size * width)) for x in self.inputs]
        result = []
        for r in range(size):
            for c in range(size):
                columns = [[] for _ in range(out_width)]
                for k in range(lanes):
                    row = (r * lanes + k) * width
                    col = ((size + c) * lanes + k) * width
                    for i in range(width):
                        for j in range(width):
                            a, b = next(drivers[row + i]), next(drivers[col + j])
                            columns[i + j].append(self.gate("sand", a, b))
                result.extend(self.reduce(columns))
        return result

    def finish(self, outputs):
        depth = max(self.levels)
        outputs = [self.pad(bit, depth) for bit in outputs]
        ids = {x: x for x in self.inputs}
        nodes = []
        for gate in sorted(self.nodes, key=lambda x: x["level"]):
            ids[gate["id"]] = len(ids)
            nodes.append(dict(id=ids[gate["id"]], op=gate["op"],
                              args=[ids[a] for a in gate["args"]], level=gate["level"]))
        return dict(name=self.name, inputs=self.inputs, nodes=nodes, depth=depth,
                    outputs=[ids[x] for x in outputs])


def build(name):
    net = Network(name)
    if name == "fa":
        result = net.add(net.inputs)
    elif name == "add2":
        low, carry = net.add([0, 2])
        result = [low, *net.add([1, 3, carry])]
    elif name == "mul2":
        result = net.products(1, 1, 2, 4)
    else:
        result = net.products(2 if name == "tile" else 1, 4, 4, 10)
    return net.finish(result)


def verilog(graph):
    """Emit the settled dual-rail equations, with one instance per graph node."""
    name = graph["name"]
    ni, no = WIDTHS[name]
    prefix = f"surf_{name}"
    lines = ["`timescale 1ns/1ps",
             "// Functional check for one word with one active rail per bit.",
             "// Pulse width, recovery, timing and storage are outside this model."]
    equations = {
        "sbuf": ("at", "af"),
        "sand": ("at & bt", "(af & bf) | (af & bt) | (at & bf)"),
        "sxor": ("(af & bt) | (at & bf)", "(af & bf) | (at & bt)"),
        "smaj": ("(at & bt) | (bt & ct) | (ct & at)", "(af & bf) | (bf & cf) | (cf & af)"),
    }
    for op in sorted({node["op"] for node in graph["nodes"]}):
        args = ", ".join(x + rail for x in "abc"[:ARITY[op]] for rail in "tf")
        yt, yf = equations[op]
        lines.extend([f"module {prefix}_{op}(input wire {args}, output wire yt, yf);",
                      f"    assign yt = {yt};", f"    assign yf = {yf};", "endmodule", ""])

    lines.extend([f"module {prefix}(input wire [{ni-1}:0] word, output wire [{no-1}:0] one, zero);",
                  f"    wire [{ni+len(graph['nodes'])-1}:0] t, f;",
                  f"    assign t[{ni-1}:0] = word;",
                  f"    assign f[{ni-1}:0] = ~word;"])
    for node in graph["nodes"]:
        i = node["id"]
        pins = ", ".join(f"t[{a}], f[{a}]" for a in [*node["args"], i])
        lines.append(f"    {prefix}_{node['op']} g{i} ({pins});")
    for i, bit in enumerate(graph["outputs"]):
        lines.extend([f"    assign one[{i}] = t[{bit}];",
                      f"    assign zero[{i}] = f[{bit}];"])
    return "\n".join([*lines, "endmodule", ""])


if __name__ == "__main__":
    out = ROOT / "build/surfing"
    out.mkdir(parents=True, exist_ok=True)
    for name in WIDTHS:
        graph = build(name)
        (out / f"{name}.json").write_text(json.dumps(graph, separators=(",", ":")) + "\n")
        (out / f"{name}.sv").write_text(verilog(graph))
        levels = Counter(node["level"] for node in graph["nodes"])
        ops = Counter(node["op"] for node in graph["nodes"])
        print(name, len(graph["nodes"]), dict(ops), list(levels.values()))
