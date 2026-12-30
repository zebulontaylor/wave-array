#!/usr/bin/env python3
"""Prove the graph's integer identity and the generated dual-rail wiring."""

from collections import Counter
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import subprocess
import tempfile

from graph import ARITY, ROOT, WIDTHS, build, verilog


def demand(ok, message):
    if not ok:
        raise ValueError(message)


def check_graph(graph):
    """Check that every physical edge spans exactly one step, including I/O."""
    ni, no = WIDTHS[graph["name"]]
    ins, outs = graph["inputs"], graph["outputs"]
    demand(ins == list(range(ni)), "wrong input bank")
    demand(len(outs) == len(set(outs)) == no, "wrong output bank")
    levels = [0] * ni
    loads = Counter(outs)
    for node in graph["nodes"]:
        i, op, args, level = (node[k] for k in ("id", "op", "args", "level"))
        demand(type(i) is int and i == len(levels), f"unexpected driver {i}")
        demand(type(level) is int and level >= levels[-1], f"unordered level at {i}")
        demand(op in ARITY and len(args) == len(set(args)) == ARITY[op], f"invalid gate at {i}")
        for a in args:
            demand(type(a) is int and 0 <= a < i and levels[a] == level - 1, f"bad edge {a}->{i}")
        levels.append(level)
        loads.update(args)
    depth = graph["depth"]
    demand(type(depth) is int and levels[-1] == depth and depth > 0, "wrong depth")
    for bit in outs:
        demand(type(bit) is int and 0 <= bit < len(levels) and levels[bit] == depth,
               f"wrong endpoint {bit}")
    for i in range(len(levels)):
        demand(1 <= loads[i] <= 2, f"fanout {loads[i]} at {i}")
    return dict(Counter(loads.values()))


def coefficients(graph):
    """Return the coefficient of each input term in the packed output."""
    check_graph(graph)
    # Buffers preserve value. Keep the original wire for each alias only
    # after checking that all those stages exist in the physical graph.
    origin = list(graph["inputs"])
    xor, carries, terms = {}, [], {}
    for node in graph["nodes"]:
        op, i = node["op"], node["id"]
        args = tuple(origin[j] for j in node["args"])
        origin.append(args[0] if op == "sbuf" else i)
        if op == "sxor":
            demand(args not in xor, f"duplicate XOR {args}")
            xor[args] = i
        elif op in ("sand", "smaj"):
            carries.append((i, args))

    weights = Counter()
    for k, bit in enumerate(graph["outputs"]):
        weights[origin[bit]] += 1 << k
    # A half adder uses XOR/AND on the same pair. A full adder uses
    # XOR(XOR(a,b),c) and majority(a,b,c). Substitute their exact integer
    # identities only when the two outputs have consecutive weights.
    for carry, args in reversed(carries):
        if len(args) == 2 and args not in xor:
            demand(max(args) < len(graph["inputs"]), f"non-input product at {carry}")
            terms[carry] = args
            continue
        pair = xor.pop(args[:2], None)
        total = pair if len(args) == 2 else xor.pop((pair, args[2]), None)
        demand(total is not None, f"missing sum for carry {carry}")
        base = weights.pop(total, 0)
        demand(base and weights.pop(carry, 0) == 2 * base, f"wrong carry weight at {carry}")
        for bit in args:
            weights[bit] += base
    demand(not xor, "unused XOR")
    if graph["name"] in ("fa", "add2"):
        terms = {i: (i,) for i in graph["inputs"]}
    demand(weights.keys() == terms.keys(), "unresolved partial products")
    result = Counter()
    for i, term in terms.items():
        result[term] += weights[i]
    return result


def run_yosys(script):
    subprocess.run(["yosys", "-q", "-e", ".*", "-p", script], cwd=ROOT, check=True)


def rtl_coefficients(module, tile):
    """Trace every unsigned term in the registered reference through three edges."""
    names = ("rows", "cols", "sums") if tile else ("a", "b", "sum")
    ni, no = WIDTHS["tile" if tile else "dot4"]
    ports = module["ports"]
    for key, width in zip((*names, "clk"), (ni // 2, ni // 2, no, 1)):
        p = ports[key]
        demand(len(p["bits"]) == width and not p.get("offset") and not p.get("upto")
               and p["direction"] == ("output" if key == names[2] else "input"),
               f"bad port {key}")
    a, b, output = (ports[key]["bits"] for key in names)
    inputs = {bit: i for i, bit in enumerate(a + b)}
    flops, arithmetic = {}, {}
    for cell in module["cells"].values():
        pins, kind, params = cell["connections"], cell["type"], cell["parameters"]
        if kind == "$scopeinfo":
            continue
        if kind == "$dff":
            demand(pins["CLK"] == ports["clk"]["bits"] and int(params["CLK_POLARITY"], 2),
                   "reference clock")
            flops.update(zip(pins["Q"], pins["D"], strict=True))
            continue
        demand(kind in ("$add", "$mul") and not any(int(params[p], 2)
               for p in ("A_SIGNED", "B_SIGNED")), f"unexpected reference operator {kind}")
        x, y, z = (tuple(pins[p]) for p in "ABY")
        mx, my = (1 << len(x)) - 1, (1 << len(y)) - 1
        bound = mx * my if kind == "$mul" else mx + my
        demand(bound < 1 << len(z), f"possible truncation at {z}")
        arithmetic[z] = kind, x, y

    terms = Counter()

    def expand(bits, shift, stage=0):
        if all(q in flops for q in bits):
            expand(tuple(flops[q] for q in bits), shift, stage + 1)
            return
        kind, x, y = arithmetic[bits]
        if kind == "$add":
            demand(stage == 1, "adder outside reference reduction stage")
            expand(x, shift, stage)
            expand(y, shift, stage)
        else:
            demand(stage == 2, "multiplier outside reference product stage")
            for i, u in enumerate(x):
                for j, v in enumerate(y):
                    terms[inputs[flops[u]], inputs[flops[v]]] += 1 << (shift + i + j)

    for offset in range(0, no, 10):
        expand(tuple(output[offset:offset + 10]), offset)
    return terms


def reference_terms(name):
    if name == "fa":
        return Counter({(0,): 1, (1,): 1, (2,): 1})
    if name == "add2":
        return Counter({(0,): 1, (1,): 2, (2,): 1, (3,): 2})
    if name == "mul2":
        return Counter({(0, 2): 1, (0, 3): 2, (1, 2): 2, (1, 3): 4})
    tile = name == "tile"
    top = "dot4_pipe"
    with tempfile.TemporaryDirectory() as tmp:
        sources = "rtl/dot4.sv"
        if tile:
            # Omit the unused validity pipeline from the arithmetic cone.
            wrapper = Path(tmp) / "reference.sv"
            wrapper.write_text("""module reference(input clk, input [31:0] rows, cols, output [39:0] sums);
    dot4_tile tile(.clk, .rows, .cols, .sums, .rst(1'b0), .in_valid(1'b1));
endmodule
""")
            sources += f' rtl/dot4_tile.sv "{wrapper}"'
            top = "reference"
        path = Path(tmp) / "ref.json"
        run_yosys(f'read_verilog -sv {sources}; prep -top {top} -flatten; '
                  f'check -assert; write_json "{path}"')
        return rtl_coefficients(json.loads(path.read_text())["modules"][top], tile)


def check_model(graph, source):
    """Prove the legal input combinations of each cell, then match its wiring."""
    prefix = "surf_" + graph["name"]
    commands = []
    for op in sorted({n["op"] for n in graph["nodes"]}):
        for values in product((0, 1), repeat=ARITY[op]):
            count = sum(values)
            result = int({"sbuf": count, "sxor": count % 2, "sand": count == 2,
                          "smaj": count >= 2}[op])
            inputs = " ".join(f"-set {p}t {x} -set {p}f {1-x}" for p, x in zip("abc", values))
            commands.append(f"sat -verify {inputs} -prove yt {result} -prove yf {1-result} {prefix}_{op}")
    with tempfile.TemporaryDirectory() as tmp:
        sv, net = Path(tmp) / "model.sv", Path(tmp) / "model.json"
        sv.write_text(source)
        run_yosys(f'read_verilog -sv "{sv}"; hierarchy -check -top {prefix}; proc; '
                  f'check -assert; write_json "{net}"; ' + "; ".join(commands))
        module = json.loads(net.read_text())["modules"][prefix]

    ports = module["ports"]
    cells = module["cells"]
    ins = ports["word"]["bits"]
    demand(len(ins) == len(graph["inputs"]), "model input width")
    inverter, = (cell for cell in cells.values() if cell["type"] == "$not")
    demand(len(cells) == len(graph["nodes"]) + 1 and inverter["connections"]["A"] == ins,
           "unexpected model logic")
    rails = list(zip(ins, inverter["connections"]["Y"], strict=True))
    for node in graph["nodes"]:
        i = node["id"]
        gate = cells[f"g{i}"]
        pins = gate["connections"]
        demand(gate["type"] == f"{prefix}_{node['op']}", f"wrong gate {i}")
        for pin, j in zip("abc", node["args"]):
            demand((pins[pin + "t"], pins[pin + "f"]) == ([rails[j][0]], [rails[j][1]]),
                   f"wrong {pin} input at {i}")
        rails.append((pins["yt"][0], pins["yf"][0]))
    for rail, port in enumerate(("one", "zero")):
        expected = [rails[i][rail] for i in graph["outputs"]]
        demand(ports[port]["bits"] == expected, f"wrong {port} wiring")
    return len(commands)


def describe(graph):
    fanout = check_graph(graph)
    nodes = graph["nodes"]
    levels = Counter(n["level"] for n in nodes)
    raw = json.dumps(graph, separators=(",", ":")) + "\n"
    return dict(depth=graph["depth"], inputs=len(graph["inputs"]), outputs=len(graph["outputs"]),
                cells=len(nodes), levels=list(levels.values()), ops=dict(Counter(n["op"] for n in nodes)),
                fanout={str(n): count for n, count in fanout.items()},
                graph_sha256=sha256(raw.encode()).hexdigest(),
                sv_sha256=sha256(verilog(graph).encode()).hexdigest(),
                terms=len(coefficients(graph)))


def prove():
    graphs = {}
    for name in WIDTHS:
        graph = build(name)
        demand(coefficients(graph) == reference_terms(name), f"{name} coefficient mismatch")
        cases = check_model(graph, verilog(graph))
        graphs[name] = describe(graph) | {"cell_sat_cases": cases}
        print(f"{name} proved {graphs[name]['terms']} weighted terms, {cases} cell SAT cases, "
              f"{graphs[name]['cells']} dual-rail cells")
    return graphs


if __name__ == "__main__":
    prove()
