"""Group two or four accepted partial syndromes before a pipelined feedback update."""

from argparse import ArgumentParser
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))
from syndrome.generate import rows, stream

DEPTH = {2: 3, 4: 4}
BUILD = ROOT / "build/fec/fold"


def tree(expressions):
    if len(expressions) == 1:
        return expressions[0]
    mid = len(expressions) // 2
    return f"({tree(expressions[:mid])} ^ {tree(expressions[mid:])})"


def supports(d, feedback):
    """Output supports of C**d or the d-term input polynomial, per root."""
    for root in range(30):
        exps = [root*8*d] if feedback else [root*8*i for i in reversed(range(d))]
        for row in rows(exps):
            operands = []
            for index in row:
                slot, bit = divmod(index, 10)
                name = "result" if feedback else ("pending" if slot == d-1 else f"group{slot}")
                operands.append(f"{name}[{10*root+bit}]")
            yield operands


def register(lines, name, expr):
    lines.extend([f"    reg [{len(expr)-1}:0] {name};", "    always @(posedge clk) begin"])
    lines.extend(f"        {name}[{i}] <= {value};" for i, value in enumerate(expr))
    lines.append("    end")


def cut(lines, name, columns, mask=False):
    """Register XORs of at most four inputs, with shared subexpressions left to the mapper."""
    expr, out = [], []
    for bit, column in enumerate(columns):
        first = len(expr)
        for i in range(0, len(column), 4):
            term = tree(column[i:i+4])
            expr.append(f"(keep_old_{bit//10} & {term})" if mask else term)
        out.append([f"{name}[{j}]" for j in range(first, len(expr))])
    register(lines, name, expr)
    return out


def replicate(lines, name, value, buffered=False):
    """Preserve one local control flop per GF symbol through the HD map."""
    lines.append("    `ifdef SKY130_FOLD")
    if buffered:
        # Keep each four-way slot decoder off the 30-flop load.
        for n in range(5):
            lines.extend([f"    wire {name}_buf_{n};",
                          f"    sky130_fd_sc_hd__buf_4 branch_{name}_{n} "
                          f"(.A({value}), .X({name}_buf_{n}));"])
    for i in range(30):
        pin = f"{name}_buf_{i//6}" if buffered else value
        lines.extend([f"    wire {name}_{i};",
                      f"    sky130_fd_sc_hd__dfxtp_1 ff_{name}_{i} "
                      f"(.CLK(clk), .D({pin}), .Q({name}_{i}));"])
    lines.append("    `else")
    for i in range(30):
        lines.extend([f"    reg {name}_{i};", f"    always @(posedge clk) {name}_{i} <= {value};"])
    lines.append("    `endif")


def fold(d):
    latency = DEPTH[d]
    pred = latency - 1
    slot = f"count[{(d-1).bit_length()-1}:0]"
    lines = [f"""// Each accepted group advances one Horner recurrence by {d} chunks.
// The result of chunk 67 appears {latency} clock edges later, including across bubbles.
module fec_fold{d}(
    input wire clk, rst, in_valid,
    input wire [299:0] partial,
    output reg out_valid,
    output reg [299:0] result
);
    reg [6:0] count;
    reg [{pred-1}:0] fire, use_old;
    reg [{latency-1}:0] last;
    reg [299:0] pending;
    always @(posedge clk) begin
        pending <= partial;
        if (rst) begin
            count <= 0;
            fire <= 0;
            last <= 0;
            out_valid <= 0;
        end else begin
            if (in_valid) count <= count == 67 ? 0 : count + 1'b1;
            fire <= {{fire[{pred-2}:0], in_valid && {slot} == {d-1}}};
            last <= {{last[{latency-2}:0], in_valid && count == 67}};
            out_valid <= last[{latency-1}];
        end
        use_old <= {{use_old[{pred-2}:0], count >= {d}}};
    end"""]
    for j in range(d-1):
        replicate(lines, f"load{j}", f"in_valid && {slot} == {j}", buffered=d == 4)
        lines.append(f"    reg [299:0] group{j};")
        for i in range(30):
            sl = f"[{10*i} +: 10]"
            lines.append(f"    always @(posedge clk) if (load{j}_{i}) group{j}{sl} <= pending{sl};")
    replicate(lines, "commit", f"fire[{pred-1}]")
    replicate(lines, "keep_old", f"use_old[{latency-3}]")

    terms = list(supports(d, False))
    for k in range(pred):
        terms = cut(lines, f"input_{k}", terms)
    assert max(map(len, terms)) == 1

    # Feedback starts from the last completed group. If a bubble occurs,
    # the product pipeline recomputes that value until the next write.
    state = list(supports(d, True))
    for k in range(d-1):
        state = cut(lines, f"state_{k}", state, mask=(k == d-2))
    assert max(map(len, state)) <= 3
    lines.append("    always @(posedge clk) begin")
    for i, (a, b) in enumerate(zip(terms, state, strict=True)):
        lines.append(f"        if (commit_{i//10}) result[{i}] <= {tree(a+b)};")
    lines += ["    end", "endmodule", ""]
    return "\n".join(lines)


def source(d):
    shell = stream("fec8x30", 8, range(30)).split("module fec_stream", 1)[1]
    return fold(d) + f"\nmodule fec_stream{d}" + shell.replace("fec_fold fold", f"fec_fold{d} fold")


def generate(out, check=False):
    if not check:
        out.mkdir(parents=True, exist_ok=True)
    for d in DEPTH:
        path = out / f"fec_stripe{d}.sv"
        text = source(d)
        if check:
            if path.read_text() != text:
                raise ValueError(f"stale RTL {path}")
        else:
            path.write_text(text)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=BUILD)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    generate(args.out, args.check)
