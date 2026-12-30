#!/usr/bin/env python3
"""Prove sparse rank allocation and divider service for both cube latencies."""

from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent


def main():
    text = (HERE / "fec_sparse.sv").read_text()
    prefix, suffix = text.split("module fec_sparse_forney #")
    logic, _ = suffix.split("endmodule", 1)
    # Bind the control properties inside a private copy. Magnitudes do
    # not feed the allocator or affect its service rate.
    instrumented = (prefix + "module fec_sparse_forney #" + logic +
                    (HERE / "control.svh").read_text() + "\nendmodule\n" +
                    """(* blackbox *) module fec_eval_lane(
    input wire clk, input wire [9:0] even, odd, omega,
    output wire hit, bad, output wire [9:0] magnitude);
endmodule
""")
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        (work / "control.sv").write_text(instrumented)
        (work / "rank.sv").write_text((HERE / "rank_check.sv").read_text())
        subprocess.run(["yosys", "-qp", "read_verilog -formal -sv control.sv rank.sv; "
                        "prep -top rank_check -flatten; chformal -lower; "
                        "sat -set-assumes -prove-asserts -verify"], cwd=work, check=True)
        print("PASS serial rank, all input masks, word saturation and window fill", flush=True)
        for extra in (0, 1):
            (work / "control.sby").write_text(f"""[options]
mode prove
[engines]
abc pdr
[script]
read -formal -sv control.sv
chparam -set EXTRA {extra} fec_sparse_forney
prep -top fec_sparse_forney
[files]
control.sv
""")
            subprocess.run(["sby", "-ft", "control.sby"], cwd=work, check=True)
            print(f"PASS window occupancy and divider availability, {15+extra} stages", flush=True)


if __name__ == "__main__":
    main()
