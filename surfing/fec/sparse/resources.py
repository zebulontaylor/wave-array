#!/usr/bin/env python3
"""Map complete Chien/Forney evaluators under identical SKY130 HD constraints."""

from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess

if __package__:
    from .run import BUILD, HERE, design
else:
    from run import BUILD, HERE, design

ARCHIVE = HERE / "resources.json"
MAP_DIR = BUILD / "maps"
CORNERS = ("tt_025C_1v80", "ff_n40C_1v95", "ss_n40C_1v40")
TOPS = {"dense": "fec_eval", "sparse": "fec_sparse"}


def inputs():
    return {"design.sv": design(False), "fec_sparse.sv": (HERE / "fec_sparse.sv").read_text()}


def recipe(top):
    return f"""read_verilog -sv ../design.sv ../fec_sparse.sv
chparam -set PIPELINED 1 {top}
synth -top {top} -flatten -noabc
dffunmap
dfflibmap -liberty tt.lib
abc -D 1506 -constr drive.constr -dont_use sky130_fd_sc_hd__lpflow_* -liberty tt.lib
clean -purge
rename -enumerate
read_liberty -lib -ignore_miss_func tt.lib
check -assert
tee -o stats.json stat -json -liberty tt.lib
write_verilog -noattr -noexpr mapped.v
"""


def timing(top):
    return f"""read_liberty $env(LIB)
read_verilog ../mapped.v
link_design {top}
set_cmd_units -time ns
create_clock -name clk -period {1000/664.0625:.12f} [get_ports clk]
set_clock_transition 0.1 [get_clocks clk]
report_checks -path_delay max -digits 6 > maximum.rpt
report_checks -path_delay min -digits 6 > minimum.rpt
report_check_types -max_slew -max_capacitance -max_fanout -violators > limits.rpt
"""


DRIVE = "set_driving_cell sky130_fd_sc_hd__buf_4\nset_load 5.0\n"


def sha(data):
    return sha256(data).hexdigest()


def execute(where, log, cmd, **env):
    with (where / log).open("w") as out:
        status = subprocess.run(cmd, cwd=where, env={**os.environ, **env},
                                stdout=out, stderr=subprocess.STDOUT)
    if status.returncode or "Error:" in (where / log).read_text():
        raise SystemExit(f"failed {cmd[0]} in {where}, see {log}")


def collect(folder, hashes):
    stats = json.loads((folder / "stats.json").read_text())
    area = stats["design"]
    row = dict(yosys=stats["creator"], mapped_sha256=sha((folder / "mapped.v").read_bytes()),
               cells=area["num_cells_by_type"], total_um2=area["area"], seq_um2=area["sequential_area"],
               flops=area["num_cells_by_type"]["sky130_fd_sc_hd__dfxtp_1"], corners={})
    for corner in CORNERS:
        path = folder / corner
        result = dict(lib_sha256=hashes[corner], sta=(path / "sta.log").read_text().splitlines()[0],
                      electrical_violations=(path / "limits.rpt").read_text().count("(VIOLATED)"))
        for kind in ("maximum", "minimum"):
            (slack,) = re.findall(r"(-?\d+\.\d+)\s+slack \(", (path / f"{kind}.rpt").read_text())
            result[kind + "_slack_ns"] = float(slack)
        row["corners"][corner] = result
    return row


def synthesize(libs, body, name, top):
    folder = MAP_DIR / name
    folder.mkdir(parents=True, exist_ok=True)
    for filename, text in body.items():
        (MAP_DIR / filename).write_text(text)
    (folder / "map.ys").write_text(recipe(top))
    (folder / "sta.tcl").write_text(timing(top))
    (folder / "drive.constr").write_text(DRIVE)
    # Keep synthesis paths out of the archived recipe and work in a
    # private copy so another run cannot change which TT library maps ABC.
    tt = folder / "tt.lib"
    tt.write_bytes(libs[CORNERS[0]].read_bytes())
    try:
        execute(folder, "yosys.log", ["yosys", "-s", "map.ys"])
    finally:
        tt.unlink()
    for corner, lib in libs.items():
        path = folder / corner
        path.mkdir(exist_ok=True)
        execute(path, "sta.log", ["sta", "-no_init", "-exit", "../sta.tcl"], LIB=str(lib))
    return collect(folder, {c: sha(path.read_bytes()) for c, path in libs.items()})


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--sky130hd", type=Path, default=os.environ.get("SKY130HD"))
    p.add_argument("--check", action="store_true")
    p.add_argument("--reports", action="store_true")
    args = p.parse_args()
    body = inputs()
    digests = {n: sha(text.encode()) for n, text in body.items()}
    digests.update({name: sha((recipe(top) + DRIVE + timing(top)).encode()) for name, top in TOPS.items()})
    if args.check:
        result = json.loads(ARCHIVE.read_text())
        if result["inputs"] != digests:
            raise ValueError("stale evaluator or mapping recipe")
    else:
        if not args.sky130hd or args.reports:
            p.error("supply --sky130hd or use --check [--reports]")
        libs = {c: args.sky130hd.resolve() / f"sky130_fd_sc_hd__{c}.lib" for c in CORNERS}
        result = dict(inputs=digests)
        for name, top in TOPS.items():
            result[name] = synthesize(libs, body, name, top)
            print(f"Mapped {name}", flush=True)
        (MAP_DIR / "resources.json").write_text(json.dumps(result, indent=2) + "\n")
    libraries = {c: result["dense"]["corners"][c]["lib_sha256"] for c in CORNERS}
    for name in TOPS:
        row = result[name]
        if (any(row["corners"][c]["lib_sha256"] != libraries[c] for c in CORNERS)
                or row["flops"] != row["cells"]["sky130_fd_sc_hd__dfxtp_1"]
                or not 0 < row["seq_um2"] < row["total_um2"]):
            raise ValueError(f"invalid {name} mapping")
        if args.reports and row != collect(MAP_DIR / name, libraries):
            raise ValueError(f"mismatched {name} reports")
        print(name, row["flops"], "DFF", row["total_um2"], "um^2, TT setup slack (ns)",
              row["corners"][CORNERS[0]]["maximum_slack_ns"])


if __name__ == "__main__":
    main()
