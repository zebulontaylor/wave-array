"""Check every coefficient and register boundary in the grouped Horner transition."""

from functools import cache
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import generate
from reference.rs544 import alpha, mul


def expected(root, output, d):
    """Independent columns for d consecutive original eight-symbol updates."""
    columns = []
    for n in range(d+1):
        for bit in range(10):
            word = (1 << bit) if n == d else 0
            for j in range(d):
                for _ in range(8):
                    word = mul(word, alpha(root))
                if j == n:
                    word ^= 1 << bit
            if word & (1 << output):
                columns.append(300*n + 10*root + bit)
    return sum(1 << k for k in columns)


def verify(module, d):
    latency = generate.DEPTH[d]

    def nets(name):
        return module["netnames"][name]["bits"]

    driver = {w: (c, i) for c in module["cells"].values() for p, wires in c["connections"].items()
              if c["port_directions"][p] == "output" for i, w in enumerate(wires)}

    def flop(q):
        cell, i = driver[q]
        p = cell["connections"]
        if (cell["type"] != "$dff" or p["CLK"] != nets("clk")
                or int(cell["parameters"]["CLK_POLARITY"], 2) != 1):
            raise ValueError("expected positive-edge register")
        return p["D"][i]

    def enabled(q, pin):
        cell, i = driver[flop(q)]
        p = cell["connections"]
        if cell["type"] != "$mux" or p["S"] != nets(pin) or p["A"][i] != q:
            raise ValueError(f"expected hold under {pin}")
        return p["B"][i]

    leaves = {}
    for j in range(d):
        name = "pending" if j == d-1 else f"group{j}"
        for i, bit in enumerate(nets(name)):
            leaves[bit] = j*300+i, latency
            if j < d-1 and enabled(bit, f"load{j}_{i//10}") != nets("pending")[i]:
                raise ValueError("wrong chunk gather")
    if [flop(q) for q in nets("pending")] != nets("partial"):
        raise ValueError("incomplete partial capture")
    leaves.update({q: (d*300+i, d) for i, q in enumerate(nets("result"))})

    @cache
    def expression(wire, age, root):
        # First component masks the old coefficient. The second includes it.
        if wire in leaves:
            column, expected_age = leaves[wire]
            if age != expected_age:
                raise ValueError(f"column {column} is {age} stages old instead of {expected_age}")
            return (1 << column, 1 << column)
        cell, i = driver[wire]
        kind, pins = cell["type"], cell["connections"]
        if kind == "$dff":
            return expression(flop(wire), age+1, root)
        if kind == "$and" and pins["A"] == nets(f"keep_old_{root}") and age == 2:
            return 0, expression(pins["B"][i], age, root)[1]
        if kind == "$xor":
            l, r = [expression(pins[k][i], age, root) for k in ("A", "B")]
            return l[0] ^ r[0], l[1] ^ r[1]
        raise ValueError(f"unexpected {kind} in feedback")

    for i, bit in enumerate(nets("result")):
        root = i // 10
        x = expected(root, i % 10, d)
        if expression(enabled(bit, f"commit_{root}"), 1, root) != (x % (1 << (d*300)), x):
            raise ValueError(f"wrong transition for result[{i}]")


def control(d):
    latency = generate.DEPTH[d]
    pred = latency - 1
    controls = {"count": 7, "fire": pred, "last": latency, "use_old": pred}
    for j in range(30):
        for signal in ["commit", "keep_old", *(f"load{k}" for k in range(d-1))]:
            controls[f"{signal}_{j}"] = 1
    decl = [f"wire [{bits-1}:0] {name};" for name, bits in controls.items()]
    checks = ["count == cnt", "fire == wr", "last == end_q", "use_old == old_q", "out_valid == valid_q"]
    for j in range(30):
        checks += [f"commit_{j} == commit_q", f"keep_old_{j} == keep_q"]
        checks += [f"load{k}_{j} == sel[{k}]" for k in range(d-1)]
    body = f"""module check(input wire clk, rst, in_valid, output wire ok);
    {chr(10).join(decl)}
    wire out_valid;
    fec_fold{d} dut(.clk(clk), .rst(rst), .in_valid(in_valid), .partial(300'b0),
                   .out_valid(out_valid), {', '.join(f'.{name}({name})' for name in controls)});
    reg [6:0] cnt;
    reg [{pred-1}:0] wr, old_q;
    reg [{latency-1}:0] end_q;
    reg [{d-2}:0] sel;
    reg valid_q, commit_q, keep_q;
    always @(posedge clk) begin
        cnt <= rst ? 0 : !in_valid ? count : count == 67 ? 0 : count+1;
        wr <= rst ? 0 : (fire << 1) | (in_valid && count%{d} == {d-1});
        end_q <= rst ? 0 : (last << 1) | (in_valid && count == 67);
        valid_q <= !rst && last[{latency-1}];
        old_q <= (use_old << 1) | (count >= {d});
        commit_q <= fire[{latency-2}];
        keep_q <= use_old[{latency-3}];
        sel <= in_valid ? 1 << (count % {d}) : 0;
    end
    assign ok = {' && '.join(checks)};
endmodule
"""
    return body, " ".join(f"fec_fold{d}/w:{k}" for k in controls)


def run(d, path, hd):
    shell, ports = control(d)
    (path/"check.sv").write_text(shell)
    (path/"fold.sv").write_text(generate.source(d))
    (path/"cells.sv").write_text("""
module sky130_fd_sc_hd__dfxtp_1(input wire CLK,D,output reg Q);
    always @(posedge CLK) Q <= D;
endmodule
module sky130_fd_sc_hd__buf_4(input wire A,output wire X);
    assign X = A;
endmodule
""")
    define = "-DSKY130_FOLD" if hd else ""
    cmd = (f"read_verilog -sv {define} cells.sv fold.sv; hierarchy -top fec_fold{d}; "
           f"proc; flatten; write_json net.json; expose {ports}; "
           "read_verilog -sv check.sv; prep -top check -flatten; "
           "sat -seq 2 -prove-skip 1 -prove ok 1 -verify")
    subprocess.run(["yosys", "-q", "-p", cmd], cwd=path, check=True)
    net = json.loads((path/"net.json").read_bytes())["modules"][f"fec_fold{d}"]
    verify(net, d)
    print(f"PASS fec_fold{d} ({'HD' if hd else 'generic'}), all 300 bit equations and control transition")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        for depth in generate.DEPTH:
            for hardware in (False, True):
                run(depth, Path(tmp), hardware)
