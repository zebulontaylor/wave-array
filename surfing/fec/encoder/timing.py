#!/usr/bin/env python3
"""Screen complete TX streams and each stage of their feedback loops with ideal clocks."""

import argparse
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import subprocess

if __package__:
    from .generate import BUILD, FEC, MAPS, maps
    from .group4.generate import source
else:
    from generate import BUILD, FEC, MAPS, maps
    from group4.generate import source

CORNERS = ("tt_025C_1v80", "ff_n40C_1v95", "ss_n40C_1v40")
TARGET_MHZ = 664.0625
ARCHIVE = Path(__file__).with_suffix(".json")


def run(folder, log, cmd, **env):
    with (folder / log).open("w") as output:
        result = subprocess.run(cmd, cwd=folder, env={**os.environ, **env},
                                stdout=output, stderr=subprocess.STDOUT)
    if result.returncode or "Error:" in (folder / log).read_text():
        raise SystemExit(f"{cmd[0]} failed, see {folder / log}")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def design(grouped):
    return "fec_encode_group4" if grouped else "fec_encode_stream"


def synthesize(directory, tt, pipelined, grouped, buffered, target_ps=1506):
    directory.mkdir(parents=True, exist_ok=True)
    top = design(grouped)
    if grouped:
        (directory / MAPS).write_text(source())
        inputs = MAPS
    else:
        (directory / MAPS).write_text(maps())
        inputs = f'{MAPS} "{FEC}/encoder/fec_encode_stream.sv"'
    sizing = ""
    unmap = ""
    if buffered:
        (directory / "drive.constr").write_text("set_driving_cell sky130_fd_sc_hd__buf_4\nset_load 5.0\n")
        # Expose clock enables as muxes so ABC can buffer the fanout to
        # hundreds of data flops. Leaving dedicated DE pins masks the load.
        unmap = "dffunmap\n"
        sizing = f"-D {target_ps} -constr drive.constr "
    (directory / "map.ys").write_text(f'''read_verilog -sv {inputs}
chparam -set PIPELINED {int(pipelined)} {top}
synth -top {top} -flatten -noabc
{unmap}dfflibmap -liberty "{tt}"
abc {sizing}-dont_use sky130_fd_sc_hd__lpflow_* -liberty "{tt}"
clean -purge
rename -enumerate
read_liberty -lib -ignore_miss_func "{tt}"
check -assert
tee -o stats.json stat -json -liberty "{tt}"
write_verilog -noattr -noexpr mapped.v
write_json mapped.json
''')
    run(directory, "yosys.log", ["yosys", "-s", "map.ys"])


def upsize(directory, tt):
    """Strengthen the same buffer and control gate families in all four maps."""
    dest = directory.with_name(directory.name + "_drive")
    dest.mkdir(exist_ok=True)
    (dest / MAPS).write_bytes((directory / MAPS).read_bytes())
    replacements = [("clkbuf_1", "buf_4"), ("buf_2", "buf_4"),
                    ("o21ai_1", "o21ai_2"), ("or2_2", "or2_4")]
    edits = "\n".join(f"chtype -set sky130_fd_sc_hd__{new} t:sky130_fd_sc_hd__{old}"
                      for old, new in replacements)
    (dest / "drive.ys").write_text(f'''read_json ../{directory.name}/mapped.json
{edits}
check -assert
tee -o stats.json stat -json -liberty "{tt}"
write_verilog -noattr -noexpr mapped.v
write_json mapped.json
''')
    run(dest, "yosys.log", ["yosys", "-s", "drive.ys"])
    return dest


def stage_names(pipelined, grouped):
    stages = ["core.direct.data"]
    if grouped:
        stages = ["expand.data", "region.data_q"]
        if pipelined:
            stages.append("region.gen_pipe.mid")
        stages.append("finish.data")
    return stages


def recurrence(module, pipelined, grouped):
    stages = stage_names(pipelined, grouped)
    flops = {q: name for name, cell in module["cells"].items()
             for q in cell["connections"].get("Q", [])}
    lines, reports = [], []
    for i, stage in enumerate(stages):
        pins = module["netnames"][stage]["bits"]
        cells = sorted({flops[bit] for bit in pins})
        lines.append(f'set stage{i} [get_cells {{{" ".join(cells)}}}]')
    for i in range(len(stages)):
        name = "feedback" + str(i)
        lines.append(f"report_checks -from $stage{i} -to $stage{(i+1)%len(stages)} "
                     f"-path_delay max -digits 6 > {name}.rpt")
        reports.append(name)
    return stages, reports, "\n".join(lines)


def read_corner(folder, reports, lib_hash):
    row = dict(lib_sha256=lib_hash,
               electrical_violations=(folder / "limits.rpt").read_text().count("(VIOLATED)"))
    for path in ["maximum", *reports, "minimum"]:
        (slack,) = re.findall(r"(-?\d+\.\d+)\s+slack \(", (folder / f"{path}.rpt").read_text())
        row[path + "_slack_ns"] = float(slack)
    return row


def screen(directory, libs, pipelined, grouped, buffered):
    top = design(grouped)
    module = json.loads((directory / "mapped.json").read_text())["modules"][top]
    stats = json.loads((directory / "stats.json").read_text())["design"]
    stages, reports, paths = recurrence(module, pipelined, grouped)
    (directory / "screen.tcl").write_text(f'''read_liberty $env(LIB)
read_verilog ../mapped.v
link_design {top}
set_cmd_units -time ns
create_clock -name clk -period {1000/TARGET_MHZ:.12f} [get_ports clk]
set_clock_transition 0.1 [get_clocks clk]
report_checks -path_delay max -digits 6 > maximum.rpt
report_checks -path_delay min -digits 6 > minimum.rpt
report_check_types -max_slew -max_capacitance -max_fanout -violators > limits.rpt
{paths}
''')
    rtl = [directory / MAPS]
    if not grouped:
        rtl.append(FEC / "encoder/fec_encode_stream.sv")
    summary = dict(target_MHz=TARGET_MHZ, pipelined=pipelined, grouped=grouped, buffered=buffered,
                   source_sha256=[digest(p) for p in rtl], netlist_sha256=digest(directory / "mapped.v"),
                   stages=stages, area_um2=stats["area"], sequential_um2=stats["sequential_area"],
                   registers=sum("Q" in c["connections"] for c in module["cells"].values()), corners={})
    for corner, lib in zip(CORNERS, libs):
        folder = directory / corner
        folder.mkdir(exist_ok=True)
        run(folder, "sta.log", ["sta", "-no_init", "-exit", "../screen.tcl"], LIB=str(lib))
        row = read_corner(folder, reports, digest(lib))
        summary["corners"][corner] = row
        print(directory.name, corner, "area", stats["area"], "ns slack (setup / stages / hold)",
              *(val for key, val in row.items() if key.endswith("_slack_ns")),
              "electrical violations", row["electrical_violations"], flush=True)
    (directory / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")


def variants(stronger=False):
    for grouped in (False, True):
        for mode, pipeline in [("pipe", True), ("wave", False)]:
            stem = "group4_" + mode if grouped else mode
            suffix = "_mux" if grouped else "_buffered_mux"
            name = stem + ("_1000_drive" if stronger else suffix)
            yield name, pipeline, grouped


def verify(reports):
    archive = json.loads(ARCHIVE.read_text())
    cases = [*variants(), *variants(True)]
    if set(archive) != {name for name, _, _ in cases}:
        raise ValueError("expected both sizing profiles for four TX maps")
    libraries = {}
    for name, pipeline, grouped in cases:
        path = BUILD / "sta" / name
        row = archive[name]
        hashes = [sha256((source() if grouped else maps()).encode()).hexdigest()]
        if not grouped:
            hashes.append(digest(FEC / "encoder/fec_encode_stream.sv"))
        stages = stage_names(pipeline, grouped)
        if (row["source_sha256"] != hashes or row["stages"] != stages or
                row["target_MHz"] != TARGET_MHZ or set(row["corners"]) != set(CORNERS) or
                (row["pipelined"], row["grouped"], row["buffered"]) != (pipeline, grouped, True)):
            raise ValueError(f"stale TX timing inputs for {name}")
        names = [f"feedback{i}" for i in range(len(stages))]
        if not (row["registers"] > 0 and 0 < row["sequential_um2"] < row["area_um2"]):
            raise ValueError(f"invalid area or register count for {name}")
        if reports:
            stats = json.loads((path / "stats.json").read_text())["design"]
            if (json.loads((path / "summary.json").read_text()) != row or
                    digest(path / "mapped.v") != row["netlist_sha256"] or
                    row["area_um2"] != stats["area"] or row["sequential_um2"] != stats["sequential_area"] or
                    row["registers"] != stats["num_cells_by_type"]["sky130_fd_sc_hd__dfxtp_1"]):
                raise ValueError(f"mismatched mapping for {name}")
        for corner, result in row["corners"].items():
            library = result["lib_sha256"]
            if (libraries.setdefault(corner, library) != library or result["electrical_violations"] or
                    not all(math.isfinite(result[key + "_slack_ns"]) for key in ["maximum", "minimum", *names])):
                raise ValueError(f"invalid corner comparison for {name} {corner}")
            if result["maximum_slack_ns"] > min(result[p + "_slack_ns"] for p in names):
                raise ValueError(f"missing critical path for {name} {corner}")
            if reports and read_corner(path / corner, names, result["lib_sha256"]) != result:
                raise ValueError(f"mismatched report for {name} {corner}")
    print("PASS four TX maps, two sizing profiles and three corners",
          "with STA reports" if reports else "(archive)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sky130hd", type=Path, default=os.environ.get("SKY130HD"))
    profile = parser.add_mutually_exclusive_group()
    profile.add_argument("--unbuffered", action="store_true", help="screen the original maps without ABC sizing")
    profile.add_argument("--stronger", action="store_true", help="target 1000 ps in ABC and strengthen control gates")
    parser.add_argument("--check", action="store_true", help="check archived inputs and timing table offline")
    parser.add_argument("--reports", action="store_true", help="also compare local mapped netlists and raw reports")
    args = parser.parse_args()
    if args.check:
        verify(args.reports)
        return
    if args.reports:
        parser.error("--reports requires --check")
    if not args.sky130hd:
        parser.error("set SKY130HD or supply --sky130hd with the directory containing SKY130 HD Liberty files")
    libs = [args.sky130hd.resolve() / f"sky130_fd_sc_hd__{corner}.lib" for corner in CORNERS]
    for path in libs:
        if not path.is_file():
            parser.error(f"missing {path}")
    for name, pipeline, grouped in variants(args.stronger):
        if args.unbuffered and grouped:
            continue
        directory = BUILD / "sta" / (name.removesuffix("_buffered_mux") if args.unbuffered
                                     else name.removesuffix("_drive"))
        synthesize(directory, libs[0], pipeline, grouped, not args.unbuffered,
                   1000 if args.stronger else 1506)
        if args.stronger:
            directory = upsize(directory, libs[0])
        screen(directory, libs, pipeline, grouped, not args.unbuffered)


if __name__ == "__main__":
    main()
