#!/usr/bin/env python3
"""Emit binary XOR maps for chunks of a 544-symbol Ethernet RS codeword."""

import argparse
from pathlib import Path

N = 544
BITS = 10
ROOTS = 30
POLYNOMIAL = 0x409
ORDER = (1 << BITS) - 1


def powers():
    """Polynomial-basis columns of multiplication by successive powers of x."""
    value = 1
    table = []
    for _ in range(ORDER):
        table.append(value)
        value <<= 1
        if value >> BITS:
            value ^= POLYNOMIAL
    if value != 1 or len(set(table)) != ORDER:
        raise ValueError("x must generate the nonzero field elements")
    return tuple(table)


ALPHA = powers()


def rows(exponents):
    """Support of each output bit of sum_i input[i] * alpha^exponents[i]."""
    columns = [ALPHA[(power + bit) % ORDER]
               for power in exponents for bit in range(BITS)]
    return [[i for i, value in enumerate(columns) if value & (1 << bit)]
            for bit in range(BITS)]


def chunk_rows(width, roots):
    # The first wire symbol is the coefficient of the highest power.
    return [row for j in roots
            for row in rows(j * i for i in reversed(range(width)))]


def parity(name, indices):
    if len(indices) == 1:
        return f"{name}[{indices[0]}]"
    mid = (len(indices) + 1) // 2
    return f"({parity(name, indices[:mid])} ^ {parity(name, indices[mid:])})"


def module(name, width, support, pipelined):
    bits = width * BITS
    mode = "pipe" if pipelined else "wave"
    lines = [
        f"module {name}_{mode}(",
        "    input wire clk,",
        f"    input wire [{bits - 1}:0] data,",
        f"    output reg [{len(support) - 1}:0] result",
        ");",
        f"    reg [{bits - 1}:0] data_q;",
    ]
    # Cut a balanced binary tree near its midpoint in logic depth.
    mid = []
    outputs = []
    for row in support:
        if pipelined:
            size = 1 << (((len(row) - 1).bit_length() + 1) // 2)
            start = len(mid)
            mid.extend(parity("data_q", row[i:i + size])
                       for i in range(0, len(row), size))
            outputs.append(parity("mid", range(start, len(mid))))
        else:
            outputs.append(parity("data_q", row))
    if mid:
        lines.append(f"    reg [{len(mid) - 1}:0] mid;")
    lines.extend(["    always @(posedge clk) begin", "        data_q <= data;"])
    for signal, expressions in (("mid", mid), ("result", outputs)):
        lines.extend(f"        {signal}[{i}] <= {expr};"
                     for i, expr in enumerate(expressions))
    lines.extend(["    end", "endmodule", ""])
    return "\n".join(lines)


def chunk(name, width, roots):
    support = chunk_rows(width, roots)
    return (f"// {width} symbols in descending polynomial order, first at data[9:0].\n"
            f"// Root exponents, low output first: {', '.join(map(str, roots))}.\n"
            + module(name, width, support, False) + "\n"
            + module(name, width, support, True))


def stream(name, width, roots):
    chunks = N // width
    count_bits = max(1, (chunks - 1).bit_length())
    size = BITS * len(roots)
    shifted = []
    for lane, j in enumerate(roots):
        for bit, row in enumerate(rows([j * width])):
            index = lane * BITS + bit
            expr = parity("result", [lane * BITS + i for i in row])
            shifted.append(f"    assign shifted[{index}] = {expr};")
    return f"""// Process {chunks} valid chunks per codeword. A bubble leaves the accumulator intact.
module fec_fold(
    input wire clk, rst, in_valid,
    input wire [{size-1}:0] partial,
    output reg out_valid,
    output reg [{size-1}:0] result
);
    reg [{count_bits-1}:0] count;
    wire [{size-1}:0] shifted;
{chr(10).join(shifted)}

    always @(posedge clk) begin
        if (rst) begin
            count <= 0;
            out_valid <= 0;
        end else begin
            out_valid <= in_valid && count == {chunks-1};
            if (in_valid) begin
                result <= count == 0 ? partial : shifted ^ partial;
                count <= count == {chunks-1} ? 0 : count + 1'b1;
            end
        end
    end
endmodule

module fec_stream #(
    parameter integer PIPELINED = 0,
    parameter integer WAVE_LATENCY = 1
)(
    input wire clk, rst, in_valid,
    input wire [{BITS*width-1}:0] data,
    output wire out_valid,
    output wire [{size-1}:0] result
);
    wire [{size-1}:0] partial;
    generate
        if (PIPELINED) begin : gen_pipe
            {name}_pipe kernel(.clk(clk), .data(data), .result(partial));
        end else begin : gen_wave
            {name}_wave kernel(.clk(clk), .data(data), .result(partial));
        end
    endgenerate

    localparam integer DELAY = (PIPELINED ? 2 : WAVE_LATENCY) + 1;
    reg [DELAY-1:0] present;
    always @(posedge clk) begin
        if (rst)
            present <= 0;
        else
            present <= {{present[DELAY-2:0], in_valid}};
    end
    fec_fold fold(.clk(clk), .rst(rst), .in_valid(present[DELAY-1]),
                  .partial(partial), .out_valid(out_valid), .result(result));
endmodule
"""


def sources(width=None, first=0, count=ROOTS):
    result = {}
    if width is None:
        for n in (4, 8):
            result[f"fec{n}.sv"] = chunk(f"fec{n}", n, [17])
        width = 8
    if not 1 <= width <= N or N % width:
        raise ValueError(f"--symbols must be a positive divisor of {N}")
    if not (0 <= first < first + count <= ROOTS):
        raise ValueError("root exponents must be in 0..29")
    roots = range(first, first + count)
    name = f"fec{width}x{count}"
    result[f"{name}.sv"] = chunk(name, width, roots)
    result["fec_stream.sv"] = stream(name, width, roots)
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=Path("build/fec/syndrome"))
    ap.add_argument("--symbols", type=int, help="symbols per launch, must divide 544")
    ap.add_argument("--first", type=int, default=0, help="lowest root exponent")
    ap.add_argument("--roots", type=int, default=ROOTS, help="number of adjacent roots")
    ap.add_argument("--check", action="store_true", help="compare existing RTL without writing")
    args = ap.parse_args()
    try:
        files = sources(args.symbols, args.first, args.roots)
    except ValueError as error:
        ap.error(str(error))
    if not args.check:
        args.out.mkdir(parents=True, exist_ok=True)
    for filename, body in files.items():
        path = args.out / filename
        if args.check:
            if not path.exists() or path.read_text() != body:
                raise SystemExit(f"stale or missing {path}")
        else:
            path.write_text(body)
    print("Checked" if args.check else "Wrote", *files, "in", args.out)


if __name__ == "__main__":
    main()
