#!/usr/bin/env python3
"""Check registered parity maps, fold state transitions and optional correction products."""

import argparse
from functools import cache
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from reference.rs544 import N, alpha, mul


def yosys(commands):
    subprocess.run(["yosys", "-q", "-p", commands], check=True)


def packed(words):
    return sum(x << (10*i) for i, x in enumerate(words))


def nets(mod, name):
    return mod["netnames"][name]["bits"]


def product(a, b):
    # Only disjoint 10-bit operands can form quadratic monomials.
    if a > b:
        a, b = b, a
    if a >= 1024 or b & 1023 or b >= 1 << 20:
        raise ValueError("unexpected product of non-linear or overlapping operands")
    return sum((b >> 10) << (20 + 10*i) for i in range(10) if a & (1 << i))


def compare(mod, names, dest, depth, columns, offset=0):
    """Extract the exact Boolean polynomial and register count of each output bit."""
    drivers = {}
    inputs = [wire for name in names for wire in nets(mod, name)]
    if len(inputs) != (offset or len(columns)) or len(inputs) != len(set(inputs)):
        raise ValueError(f"wrong or aliased inputs for {names}")
    if len(nets(mod, dest)) != max(columns).bit_length():
        raise ValueError(f"wrong width for {dest}")
    for cell in mod["cells"].values():
        for port, direction in cell["port_directions"].items():
            if direction == "output":
                for i, wire in enumerate(cell["connections"][port]):
                    drivers[wire] = (cell, i)

    @cache
    def expr(wire):
        if wire in inputs:
            return 0, 1 << inputs.index(wire)
        cell, i = drivers[wire]
        kind, pins = cell["type"], cell["connections"]
        if kind == "$dff":
            if pins["CLK"] != nets(mod, "clk") or int(cell["parameters"]["CLK_POLARITY"], 2) != 1:
                raise ValueError("unexpected clock")
            delay, mask = expr(pins["D"][i])
            return delay+1, mask
        if kind not in ("$xor", "$reduce_xor", "$and"):
            raise ValueError(f"unsupported operator {kind} feeding {dest}")
        fanin = pins["A"] if kind == "$reduce_xor" else [pins["A"][i], pins["B"][i]]
        delay, mask = expr(fanin[0])
        for net in fanin[1:]:
            t, rhs = expr(net)
            if t != delay:
                raise ValueError(f"unaligned XOR or product terms feeding {dest}")
            mask = product(mask, rhs) if kind == "$and" else mask ^ rhs
        return delay, mask

    for bit, wire in enumerate(nets(mod, dest)):
        expected = sum(((word >> bit) & 1) << (offset+j) for j, word in enumerate(columns))
        actual = expr(wire)
        if actual != (depth, expected):
            raise ValueError(f"{dest}[{bit}] got {actual}, expected {(depth, expected)}")


def chunks(modules, name, width, roots):
    columns = []
    for bit in range(10*width):
        vector = []
        for j in roots:
            value = 0
            for k in range(width):
                symbol = (1 << (bit % 10)) if k == bit//10 else 0
                value = mul(value, alpha(j)) ^ symbol
            vector.append(value)
        columns.append(packed(vector))
    for suffix, depth in (("wave", 2), ("pipe", 3)):
        compare(modules[f"{name}_{suffix}"], ["data"], "result", depth, columns)
    print(f"Proved {name} wave and pipe maps, {10*width} inputs to {10*len(roots)} outputs")


def fold(path, scratch):
    # Compare one step from arbitrary state against eight zero-symbol Horner
    # updates followed by addition of the new partial. No reset assumption.
    rows = []
    for j in range(30):
        columns = []
        for bit in range(10):
            value = 1 << bit
            for _ in range(8):
                value = mul(value, alpha(j))
            columns.append(value)
        for i in range(10):
            mask = sum(1 << k for k, value in enumerate(columns) if value & (1 << i))
            rows.append(f"assign prior[{10*j+i}] = ^(result[{10*j} +: 10] & 10'd{mask});")
    test = scratch / "fold.sv"
    test.write_text("""
module check(input wire clk, rst, in_valid, input wire [299:0] partial, output wire ok);
    wire [6:0] count;
    wire [299:0] result, prior;
    wire out_valid;
    fec_fold dut(.*);
    reg [6:0] next_count;
    reg [299:0] next_result;
    reg next_done;
""" + "\n".join(rows) + """
    always @(posedge clk) begin
        next_done <= !rst && in_valid && count == 67;
        if (rst) next_count <= 0;
        else if (!in_valid) next_count <= count;
        else next_count <= count == 67 ? 0 : count + 1;

        if (rst || !in_valid) next_result <= result;
        else next_result <= partial ^ (count != 0 ? prior : 300'b0);
    end
    assign ok = count == next_count && out_valid == next_done && result == next_result;
endmodule
""")
    yosys(f'read_verilog -sv "{path}"; proc; expose fec_fold/w:count; '
          f'read_verilog -sv "{test}"; prep -top check -flatten; '
          'sat -seq 2 -prove-skip 1 -prove ok 1 -verify')
    print("Proved full 30-root fold transition for arbitrary state, partial, reset and validity")


def correction(modules):
    # Three transforms for each of eight positions, ordered even, odd, Omega.
    columns = []
    for bit in range(310):
        power = (bit // 10) % 16
        field = 2 if bit >= 160 else power % 2
        digits = [0] * 24
        for k in range(8):
            digits[3*k + field] = mul(1 << (bit % 10), alpha(k*power))
        columns.append(packed(digits))
    for suffix, n in (("wave", 2), ("pipe", 3)):
        compare(modules[f"fec_chien_{suffix}"], ["data"], "result", n, columns)
    for exponent, name, src in ((1-N, "first", ["locator", "evaluator"]), (8, "advanced", ["state"])):
        support = [mul(1 << (bit % 10), alpha(exponent*((bit//10) % 16))) << (10*(bit//10))
                   for bit in range(310)]
        compare(modules["fec_eval"], src, name, 0, support)
    print("Proved eight-position Chien maps, coefficient initialization and advancement")


def multipliers(modules):
    checked = set()
    for name, mod in modules.items():
        if "fec_eval_mul" not in name:
            continue
        power = int(mod["parameter_default_values"]["POWER"], 2)
        columns = []
        for i in range(10):
            value = 1
            for _ in range(power):
                value = mul(value, 1 << i)
            columns.extend(mul(value, 1 << j) for j in range(10))
        compare(mod, ["lhs", "rhs"], "q", 3, columns, offset=20)
        checked.add(power)
    if checked != {2, 4, 16}:
        raise ValueError(f"unexpected multiplier powers {checked}")
    print("Proved all three registered field products for arbitrary 10-bit operands")


def chain(modules):
    """Compose the proven multiplier exponents and count registers along both operands."""
    mod = modules["fec_eval_lane"]
    drivers = {}
    for cell in mod["cells"].values():
        pins, kind = cell["connections"], cell["type"]
        if kind == "$dff" and len(pins["Q"]) == 10:
            if pins["CLK"] != nets(mod, "clk") or int(cell["parameters"]["CLK_POLARITY"], 2) != 1:
                raise ValueError("incorrect coefficient clock")
            drivers[tuple(pins["Q"])] = (0, pins)
        elif "fec_eval_mul" in kind:
            if pins["clk"] != nets(mod, "clk"):
                raise ValueError("incorrect multiplier clock")
            power = int(modules[kind]["parameter_default_values"]["POWER"], 2)
            drivers[tuple(pins["q"])] = (power, pins)

    def trace(bus):
        if bus == nets(mod, "odd"):
            return 1, 0, 0
        if bus == nets(mod, "omega"):
            return 0, 1, 0
        power, pins = drivers[tuple(bus)]
        if power == 0:
            d, w, t = trace(pins["D"])
            return d, w, t+1
        a, b, t = trace(pins["lhs"])
        c, d, u = trace(pins["rhs"])
        if t != u:
            raise ValueError("unaligned field product")
        return a*power+c, b*power+d, t+3

    result = trace(nets(mod, "magnitude"))
    if result != (1022, 1, 15):
        raise ValueError(f"wrong exponents or delay {result}")
    print("Proved the 15-stage product computes odd^1022 * Omega")


def flags(path, scratch):
    test = scratch / "flags.sv"
    test.write_text("""
module check(input wire clk, input wire [9:0] even, odd, omega, output wire ok);
    wire hit, bad;
    wire [9:0] magnitude;
    fec_eval_lane dut(.*);
    reg [14:0] found, fault;
    wire root = (even ^ odd) == 0;
    always @(posedge clk) begin
        found <= {found[13:0], root};
        fault <= {fault[13:0], root && !(|odd && |omega)};
    end
    assign ok = found[14] == hit && fault[14] == bad;
endmodule
""")
    yosys(f'read_verilog -sv "{path}" "{test}"; prep -top check -flatten; '
          'sat -seq 16 -prove-skip 15 -prove ok 1 -verify')
    print("Proved root and invalid-magnitude flags arrive with the product")


def control(paths, scratch):
    test = scratch / "control.sv"
    test.write_text("""
module check #(parameter L = 18)(
    input wire clk, rst, in_valid,
    input wire [159:0] locator,
    input wire [149:0] evaluator,
    output wire ok
);
    wire [309:0] state, first, advanced;
    wire [7:0] roots, invalid;
    wire [79:0] delta;
    wire [3:0] root_count;
    wire [6:0] left;
    wire [L-1:0] valid;
    wire out_valid, failed;
    fec_eval dut(.*);
    reg [309:0] next_state;
    reg [L-1:0] next_valid;
    reg [6:0] next_left;
    reg next_bad;
    reg [3:0] next_count;
    always @(posedge clk) begin
        next_state <= in_valid ? first : advanced;
        next_valid <= rst ? 0 : {valid[L-2:0], left > 0};
        if (rst) next_left <= 0;
        else if (in_valid) next_left <= 68;
        else if (left == 0) next_left <= 0;
        else next_left <= left - 1;
        next_bad <= invalid != 0;
        next_count <= {3'd0,roots[0]} + {3'd0,roots[1]} + {3'd0,roots[2]} + {3'd0,roots[3]}
                    + {3'd0,roots[4]} + {3'd0,roots[5]} + {3'd0,roots[6]} + {3'd0,roots[7]};
    end
    assign ok = state == next_state && valid == next_valid && left == next_left &&
        out_valid == next_valid[L-1] && failed == (next_valid[L-1] && next_bad) &&
        root_count == next_count;
endmodule
""")
    files = " ".join(f'"{path}"' for path in paths)
    exposed = " ".join("fec_eval/w:" + name
                       for name in "state first advanced roots invalid left valid".split())
    for pipe in (0, 1):
        yosys(f'read_verilog -sv {files}; chparam -set PIPELINED {pipe} fec_eval; '
              f'proc; expose {exposed}; read_verilog -sv "{test}"; '
              f'chparam -set L {18+pipe} check; prep -top check -flatten; '
              'sat -seq 2 -prove-skip 1 -prove ok 1 -verify')
    print("Proved both coefficient updates, output schedules, failure flags and root counts")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--syndrome", type=Path, default=Path("build/fec/syndrome"))
    ap.add_argument("--eval", type=Path, help="also check a generated fec_eval directory")
    args = ap.parse_args()
    with TemporaryDirectory() as directory:
        scratch = Path(directory)
        files = [args.syndrome / f"{name}.sv" for name in ("fec4", "fec8", "fec8x30", "fec_stream")]
        if args.eval:
            files.extend(args.eval / name for name in ("fec_chien.sv", "fec_eval.sv"))
        rtl = " ".join(f'"{f}"' for f in files)
        out = scratch / "rtl.json"
        write = f'proc; opt_clean; check -assert; write_json "{out}"'
        yosys(f"read_verilog -sv {rtl}; {write}")
        modules = json.loads(out.read_text())["modules"]
        chunks(modules, "fec4", 4, [17])
        chunks(modules, "fec8", 8, [17])
        chunks(modules, "fec8x30", 8, range(30))
        fold(files[3], scratch)
        if args.eval:
            correction(modules)
            yosys(f"read_verilog -sv {rtl}; hierarchy -top fec_eval; {write}")
            hierarchy = json.loads(out.read_text())["modules"]
            multipliers(hierarchy)
            chain(hierarchy)
            flags(files[-1], scratch)
            control(files[-2:], scratch)


if __name__ == "__main__":
    main()
