#!/usr/bin/env python3
"""Generate the four-clock, 32-symbol lookahead encoder."""

from argparse import ArgumentParser
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
FEC = HERE.parents[1]
sys.path.insert(0, str(FEC))
from reference.rs544 import K, encode
from syndrome.generate import parity

BUILD = FEC.parents[1] / "build/fec/encoder/group4"
RTL = "fec_tx_group4.sv"


def groups():
    """M32 columns from the remainder of each basis bit in a 32-symbol suffix."""
    masks = [[0] * 64 for _ in range(300)]
    for i in range(320):
        payload = [0] * K
        payload[K - 32 + i // 10] = 1 << (i % 10)
        for j, value in enumerate(encode(payload)[K:]):
            for bit in range(10):
                if value >> bit & 1:
                    masks[10*j+bit][i//5] |= 1 << (i % 5)
    return [[31*i + mask-1 for i, mask in enumerate(row) if mask] for row in masks]


def stage(lines, name, inputs, rows):
    lines.append(f"    wire [{len(rows)-1}:0] {name};")
    for index, row in enumerate(rows):
        lines.append(f"    assign {name}[{index}] = {parity(inputs, row)};")


def cuts(rows):
    terms, outputs = [], []
    for row in rows:
        start = len(terms)
        terms.extend(row[i:i+4] for i in range(0, len(row), 4))
        outputs.append(range(start, len(terms)))
    return terms, outputs


def source():
    # Reuse all 31 nonempty parities of each five-bit input slice.
    lut = [[base+b for b in range(5) if mask >> b & 1]
           for base in range(0, 320, 5) for mask in range(1, 32)]
    mid, remaining = cuts(groups())
    top, final = cuts(remaining)
    lines = ["""module fec_group4_expand(
    input wire [319:0] data, output wire [1983:0] result
);"""]
    stage(lines, "terms", "data", lut)
    lines.append(f"""    assign result = terms;
endmodule

module fec_group4_region #(parameter integer PIPELINED = 1)(
    input wire clk, input wire [1983:0] data, output reg [{len(top)-1}:0] result
);
    reg [1983:0] data_q;
    always @(posedge clk) data_q <= data;""")
    stage(lines, "part", "data_q", mid)
    lines.append(f"""    wire [{len(mid)-1}:0] selected;
    generate
        if (PIPELINED) begin : gen_pipe
            reg [{len(mid)-1}:0] mid;
            always @(posedge clk) mid <= part;
            assign selected = mid;
        end else begin : gen_wave
            assign selected = part;
        end
    endgenerate""")
    stage(lines, "reduced", "selected", top)
    lines.append(f"""    always @(posedge clk) result <= reduced;
endmodule

module fec_group4_finish(
    input wire [{len(top)-1}:0] data, output wire [299:0] result
);""")
    stage(lines, "terms", "data", final)
    lines.append(f"""    assign result = terms;
endmodule

module fec_encode_group4 #(parameter integer PIPELINED = 1)(
    input wire clk, rst, in_valid,
    input wire [79:0] data,
    output reg out_valid,
    output reg [79:0] result
);
    reg [6:0] beat;
    reg [299:0] previous;
    reg [319:0] feedback;
    wire [1983:0] expanded;
    wire [{len(top)-1}:0] reduced;
    wire [299:0] remainder;
    fec_group4_expand expand(.data(feedback), .result(expanded));
    fec_group4_region #(.PIPELINED(PIPELINED)) region(
        .clk, .data(expanded), .result(reduced));
    fec_group4_finish finish(.data(reduced), .result(remainder));

    // Block zero has 30 leading zeros. Each later block absorbs the
    // prior remainder in its first 30 symbols before polynomial division.
    always @(posedge clk) begin
        if (rst)
            beat <= 0;
        else if (in_valid) begin
            beat <= beat == 67 ? 0 : beat + 1'b1;
            previous <= {{data, previous[299:80]}};
            if (beat[1:0] == 0)
                feedback <= {{data[19:0], beat == 0 ? 300'b0 : previous ^ remainder}};
        end
    end

    reg [319:0] systematic;
    reg [239:0] pending;
    reg [3:0] present, mixed, tail;
    always @(posedge clk) begin
        systematic <= {{systematic[239:0], data}};
        mixed <= {{mixed[2:0], beat == 64}};
        tail <= {{tail[2:0], beat > 64}};
        if (rst) begin
            present <= 0;
            out_valid <= 0;
        end else begin
            present <= {{present[2:0], in_valid}};
            out_valid <= present[3];
            if (present[3] && mixed[3]) begin
                result <= {{remainder[59:0], systematic[259:240]}};
                pending <= remainder[299:60];
            end else if (present[3] && tail[3]) begin
                result <= pending[79:0];
                pending <= {{80'b0, pending[239:80]}};
            end else
                result <= systematic[319:240];
        end
    end
endmodule
""")
    return "\n".join(lines)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    path = BUILD / RTL
    text = source()
    if args.check:
        if not path.exists() or path.read_text() != text:
            raise SystemExit(f"stale or missing {path}")
    else:
        BUILD.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    print("Checked" if args.check else "Wrote", path)
