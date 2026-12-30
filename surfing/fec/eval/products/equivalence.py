#!/usr/bin/env python3
"""Compare both Forney lanes one registered product at a time at matched ages."""

from argparse import ArgumentParser
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from active import FEC, replacement

sys.path.insert(0, str(FEC))
from eval.generate import corrector
from eval.products.generate import source


def delayed(name, start, cycles):
    lines = []
    previous = start
    for i in range(cycles):
        signal = f"{name}_{i}"
        lines += [f"    reg [9:0] {signal};",
                  f"    always @(posedge clk) {signal} <= {previous};"]
        previous = signal
    return "\n".join(lines), previous


def cut(rtl, stage, first):
    """Expose this product and supply unconstrained operands at the preceding cut."""
    split = rtl.index("module fec_eval_lane")
    start = rtl.index("    // odd", split)
    last = rtl.index("endmodule", start)
    lane = rtl[start:last]
    powers = [3, 15, 255, 511]
    if stage > first:
        # The preceding stage has already established equality at this pin
        # for every stream, including the denominator carried alongside it.
        tail = lane.index(f" m{stage}(")
        start_mul = lane.rindex("    fec_eval_mul", 0, tail)
        stop = lane.index("    wire [9:0] powered") if "powered" in lane else lane.index("    fec_eval_mul")
        lane = lane[:stop] + f"    assign d{powers[stage-1]} = previous;\n" + lane[start_mul:]
    if stage < 4:
        lane = lane[:lane.rindex("    fec_eval_mul", 0, lane.index(f" m{stage+1}("))]
        lane += f"    assign magnitude = d{powers[stage]};\n"
    return """(input wire clk, input wire [9:0] odd, even, omega, previous,
    output wire hit, bad, output wire [9:0] magnitude);
""" + lane + "endmodule\n"


def miter(exponent, latency, stage):
    extra = max(0, latency - (2 if exponent == 3 else 5))
    baseline = corrector()
    implementation = replacement(baseline, exponent, latency)
    previous = implementation.split("module fec_eval_lane", 1)[0]
    if previous != baseline.split("module fec_eval_lane", 1)[0]:
        raise ValueError("replacement changed the multiplier definition")
    first = 0 if exponent == 3 else 1
    original = "module original" + cut(baseline, stage, first)
    candidate = "module candidate" + cut(implementation, stage, first)
    graph_name = f"fec_pow{exponent}_wave"
    model = source(f"pow{exponent}").replace(graph_name, "field_power")
    qregs, final = delayed("q", "power", latency-1)
    oldregs, expected = delayed("r", "reference", extra)
    pregs, drive = delayed("prior", "previous", extra)
    match = f"observed == {expected}"
    flagregs = ""
    if stage == 4:
        flagregs, flags = delayed("flags", "{8'd0, old_hit, old_bad}", extra)
        match += f" && {{8'd0, new_hit, new_bad}} == {flags}"
    return previous + original + candidate + model + f"""
module {graph_name}(input wire clk, input wire [9:0] data, output wire [9:0] result);
    wire [9:0] power;
    field_power power_map(.clk, .data, .result(power));
{qregs}
    assign result = {final};
endmodule

module check_lane(input wire clk, input wire [9:0] even, odd, omega, previous, output wire ok);
    wire [9:0] reference, observed;
    wire old_hit, new_hit, old_bad, new_bad;
{pregs}
    original base(.clk, .even, .odd, .omega, .previous,
                  .hit(old_hit), .bad(old_bad), .magnitude(reference));
    candidate subject(.clk, .even, .odd, .omega, .previous({drive}),
                      .hit(new_hit), .bad(new_bad), .magnitude(observed));
{oldregs}
{flagregs}
    assign ok = {match};
endmodule
""", 3*(stage+1)+extra


def prove(exponent, latency):
    if exponent not in (3, 15) or not 1 <= latency <= 6:
        raise ValueError("unsupported capture")
    with TemporaryDirectory() as temp:
        path = Path(temp) / "lane.sv"
        for stage in range(0 if exponent == 3 else 1, 5):
            rtl, delay = miter(exponent, latency, stage)
            path.write_text(rtl)
            script = (f'read_verilog -sv "{path}"; prep -top check_lane -flatten; '
                      f'sat -seq {delay+1} -prove-skip {delay} -prove ok 1 -verify')
            subprocess.run(["yosys", "-q", "-p", script], check=True)
            print(f"Proved power {exponent} at k+{latency}, stage {stage}, age {delay}")


if __name__ == "__main__":
    ap = ArgumentParser(description=__doc__)
    ap.add_argument("--power", type=int, default=3)
    ap.add_argument("--latency", type=int, default=3)
    args = ap.parse_args()
    prove(args.power, args.latency)
