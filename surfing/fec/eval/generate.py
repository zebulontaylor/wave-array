#!/usr/bin/env python3
"""Generate eight-position Chien evaluation and Forney correction logic."""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syndrome.generate import ALPHA, BITS, N, module, parity, rows

LANES = 8
TERMS = 16 + 15
BEATS = N // LANES
LATENCY = 18


def chien_rows():
    """Evaluate even and odd locator powers and all evaluator powers per lane."""
    result = []
    for lane in range(LANES):
        for indices in (range(0, 16, 2), range(1, 16, 2), range(16, TERMS)):
            support = rows(lane * (j % 16) for j in indices)
            for row in support:
                result.append([BITS * indices[k // BITS] + k % BITS for k in row])
    return result


def chien():
    support = chien_rows()
    return ("// Low 160 bits hold C, high 150 hold Omega, preweighted for lane 0.\n"
            "// Each output lane contains {Omega(x), x*C'(x), even(x)}.\n"
            + module("fec_chien", TERMS, support, False) + "\n"
            + module("fec_chien", TERMS, support, True))


def transform(dst, src, exponents):
    lines = []
    for j in range(TERMS):
        for bit, row in enumerate(rows([exponents * (j % 16)])):
            expr = parity(src, [j * BITS + k for k in row])
            lines.append(f"    assign {dst}[{j*BITS + bit}] = {expr};")
    return "\n".join(lines)


def linear(dst, src, size, power=1):
    # In characteristic two, raising to any 2^k is a binary-linear transform.
    lines = []
    for bit in range(BITS):
        row = [k for k in range(size) if ALPHA[k * power] & (1 << bit)]
        expr = parity(src, row)
        lines.append(f"    assign {dst}[{bit}] = {expr};")
    return "\n".join(lines)


def polynomial():
    lines = []
    for degree in range(2 * BITS - 1):
        terms = [f"(a[{i}] & b[{degree-i}])"
                 for i in range(BITS) if 0 <= degree - i < BITS]
        expr = terms[0] if len(terms) == 1 else "^{" + ", ".join(terms) + "}"
        lines.append(f"        product[{degree}] <= {expr};")
    return "\n".join(lines)


def corrector():
    return f"""// Each multiplier takes three rising edges for Frobenius, product and reduction.
module fec_eval_mul #(parameter integer POWER = 2)(
    input wire clk,
    input wire [9:0] lhs, rhs,
    output reg [9:0] q
);
    wire [9:0] square, fourth, sixteenth, reduced;
    reg [9:0] a, b;
    reg [18:0] product;

{linear("square", "lhs", 10, 2)}
{linear("fourth", "lhs", 10, 4)}
{linear("sixteenth", "lhs", 10, 16)}
{linear("reduced", "product", 19)}

    always @(posedge clk) begin
        a <= POWER == 2 ? square : POWER == 4 ? fourth : sixteenth;
        b <= rhs;
{polynomial()}
        q <= reduced;
    end
endmodule

module fec_eval_lane(
    input wire clk,
    input wire [9:0] even, odd, omega,
    output wire hit, bad,
    output wire [9:0] magnitude
);
    // odd = x*C'(x). The five products yield Omega(x) * odd^1022.
    wire [9:0] d3, d15, d255, d511;
    reg [9:0] d [0:8];
    reg [9:0] numerator [0:11];
    reg [14:0] roots, invalid;
    integer i;

    always @(posedge clk) begin
        d[0] <= odd;
        numerator[0] <= omega;
        for (i=1; i<9; i=i+1) d[i] <= d[i-1];
        for (i=1; i<12; i=i+1) numerator[i] <= numerator[i-1];
        roots <= {{roots[13:0], even == odd}};
        invalid <= {{invalid[13:0], odd == 0 || omega == 0}};
    end
    fec_eval_mul #(.POWER(2))  m0(.clk(clk), .lhs(odd),  .rhs(odd),           .q(d3));
    fec_eval_mul #(.POWER(4))  m1(.clk(clk), .lhs(d3),   .rhs(d3),            .q(d15));
    fec_eval_mul #(.POWER(16)) m2(.clk(clk), .lhs(d15),  .rhs(d15),           .q(d255));
    fec_eval_mul #(.POWER(2))  m3(.clk(clk), .lhs(d255), .rhs(d[8]),          .q(d511));
    fec_eval_mul #(.POWER(2))  m4(.clk(clk), .lhs(d511), .rhs(numerator[11]), .q(magnitude));

    assign hit = roots[14];
    assign bad = hit && invalid[14];
endmodule

module fec_eval #(
    parameter integer PIPELINED = 0,
    parameter integer WAVE_LATENCY = 1
)(
    input wire clk, rst, in_valid,
    input wire [159:0] locator,
    input wire [149:0] evaluator,
    output wire out_valid,
    output wire [79:0] delta,
    output reg [3:0] root_count,
    output wire failed
);
    wire [309:0] coefficients = {{evaluator, locator}};
    wire [309:0] first, advanced;
    reg [309:0] state;
    wire [239:0] values;
    wire [7:0] roots, invalid;
    reg [6:0] left;
    reg bad;
    localparam integer DELAY = {LATENCY-1} + (PIPELINED ? 2 : WAVE_LATENCY);
    reg [DELAY-1:0] valid;

    // Each coefficient j is scaled by x^j. Advance x by eight positions per clock.
{transform("first", "coefficients", 1-N)}
{transform("advanced", "state", LANES)}

    always @(posedge clk) begin
        state <= in_valid ? first : advanced;
        if (rst) begin
            left <= 0;
            valid <= 0;
        end else begin
            if (in_valid)
                left <= {BEATS};
            else if (left != 0)
                left <= left - 1'b1;
            valid <= {{valid[DELAY-2:0], left != 0}};
        end
    end
    generate
        if (PIPELINED) begin : gen_pipe
            fec_chien_pipe kernel(.clk(clk), .data(state), .result(values));
        end else begin : gen_wave
            fec_chien_wave kernel(.clk(clk), .data(state), .result(values));
        end
        genvar i;
        for (i=0; i<8; i=i+1) begin : gen_lane
            wire [9:0] magnitude;
            reg [9:0] correction;
            fec_eval_lane lane(.clk(clk), .even(values[30*i +: 10]),
                .odd(values[30*i+10 +: 10]), .omega(values[30*i+20 +: 10]),
                .hit(roots[i]), .bad(invalid[i]), .magnitude(magnitude));
            always @(posedge clk)
                correction <= roots[i] ? magnitude : 10'b0;
            assign delta[10*i +: 10] = correction;
        end
    endgenerate
    always @(posedge clk) begin
        root_count <= roots[0] + roots[1] + roots[2] + roots[3] +
                      roots[4] + roots[5] + roots[6] + roots[7];
        bad <= |invalid;
    end
    assign out_valid = valid[DELAY-1];
    assign failed = bad && out_valid;
endmodule
"""


def generate(out, check=False):
    if not check:
        out.mkdir(parents=True, exist_ok=True)
    for name, body in (("fec_chien.sv", chien()), ("fec_eval.sv", corrector())):
        path = out / name
        if check:
            if not path.exists() or path.read_text() != body:
                raise SystemExit(f"stale or missing {path}")
        else:
            path.write_text(body)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=Path("build/fec/eval"))
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    generate(args.out, args.check)
    print("Checked" if args.check else "Wrote", "fec_chien.sv fec_eval.sv in", args.out)
