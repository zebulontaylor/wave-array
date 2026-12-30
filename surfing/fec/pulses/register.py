"""Place monitored pulse models between rising-edge launch and capture registers."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pulses.adapter import NOMINAL, model


def phase(depth):
    """Center the output pulse on the second subsequent rising edge."""
    offset = 2*NOMINAL.period_ps - depth*NOMINAL.pitch_ps - NOMINAL.width_ps//2
    if min(offset, NOMINAL.period_ps-offset-NOMINAL.width_ps) < NOMINAL.guard_ps:
        raise ValueError(f"depth {depth} cannot center both edges under the launch guard")
    return offset


def wrapper(top, widths, depth, *, name=None):
    """Return a pulse receiver with two-clock latency and diagnostic counters."""
    name = name or top
    if (not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*_wave", top)
            or not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", name)):
        raise ValueError("expected plain module identifiers")
    ni, no = widths
    pulse = top.removesuffix("_wave") + "_pulses"
    return f"""`timescale 1ps/1fs

module {name}(input wire clk, input wire [{ni-1}:0] data, output logic [{no-1}:0] result);
    localparam integer OPEN_PS = {phase(depth)};
    logic [{ni-1}:0] word;
    wire [{no-1}:0] one, zero;
    bit fire;
    {pulse} dut (.word, .fire, .one, .zero);

    // X/Z at the interface suppresses a launch. Its capture must stay
    // unknown, so use of an uninitialized word is visible downstream.
    bit [1:0] expected;
    int launches, captures;
    bit started;
    time last_edge;
    always @(posedge clk) begin
        if (started && $time-last_edge != dut.PERIOD_PS)
            $fatal(1, "%m unexpected clock period");
        last_edge = $time;
        started = 1;
        word <= data;
        expected <= {{expected[0], !$isunknown(data)}};
        if (expected[1]) begin
            if ((one ^ zero) !== '1)
                $fatal(1, "%m invalid rails at capture");
            result <= one;
            captures++;
        end else begin
            result <= 'x;
        end
    end

    always @(posedge clk) begin
        #OPEN_PS;
        if (!$isunknown(word)) begin
            launches++;
            fire = 1;
        end
        #(dut.WIDTH_PS) fire = 0;
    end
endmodule
"""


def generate():
    from eval.generate import chien
    from syndrome.generate import sources
    chunks = sources()
    modules, report = [], {}
    for top, body, widths in (("fec8x30_wave", chunks["fec8x30.sv"], (80, 300)),
                              ("fec_chien_wave", chien(), (310, 240))):
        event, row = model(top, body, widths)
        pipe = "module " + top.removesuffix("_wave") + "_pipe("
        if body.count(pipe) != 1:
            raise ValueError(f"missing pipelined companion in {top}")
        modules += [event, wrapper(top, widths, row["depth"]), body[body.index(pipe):]]
        report[top] = dict(row, launch_phase_ps=phase(row["depth"]), latency=2)
    return {"register.sv": "\n".join(modules),
            "register.json": json.dumps(report, sort_keys=True, indent=2)+"\n"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("build/fec/pulses"))
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        files = generate()
        if not args.check:
            args.out.mkdir(parents=True, exist_ok=True)
        for name, content in files.items():
            path = args.out/name
            if path.is_symlink():
                raise ValueError(f"unexpected symlink {path}")
            if args.check:
                if path.read_text() != content:
                    raise ValueError(f"stale generated file {path}")
            else:
                path.write_text(content)
        for name, row in json.loads(files["register.json"]).items():
            print(f"PASS {name} {row['depth']} levels, launch at {row['launch_phase_ps']} ps, "
                  f"sample at {row['latency']*NOMINAL.period_ps} ps")
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode)
    except (OSError, KeyError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
