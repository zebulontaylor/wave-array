#!/usr/bin/env python3
"""Check saved graph results or collect a new proof and CAE run."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

from graph import ROOT, WIDTHS, build
from prove import demand, describe, prove

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results.json"
COMPILER = "Y-2026.03_Full64"
LOGS = ("version.log", "compile.log", "simulation.log", "summary.log")
SOURCES = ("rtl/dot4.sv", "rtl/dot4_tile.sv", "surfing/surfing_tb.sv")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def sources(tile):
    return {"vcs": {**{p: digest(ROOT / p) for p in SOURCES},
                    "build/surfing/tile.sv": tile["sv_sha256"]},
            "checks": {"surfing/graph.py": digest(HERE / "graph.py"),
                       "build/surfing/tile.json": tile["graph_sha256"]}}


def capture(run):
    graphs = prove()
    inputs = sources(graphs["tile"])
    for file, key in [("inputs.sha256", "vcs"), ("checks.sha256", "checks")]:
        lines = (run / file).read_text().splitlines()
        demand(sorted(lines) == sorted(f"{v}  {k}" for k, v in inputs[key].items()),
               f"{file} differs from the proved sources")
    for path in ("tile.json", "tile.sv"):
        key = "checks" if path.endswith("json") else "vcs"
        demand(digest(run / path) == inputs[key]["build/surfing/" + path], f"changed {path}")
    version = (run / "version.log").read_text()
    summary = (run / "summary.log").read_text()
    demand(f"Compiler version = VCS {COMPILER}" in version and
           f"VCS {COMPILER}  top surfing_tb" in summary, "wrong compiler or top")
    demand(summary.endswith("Regression exit code 0\nLog transfer exit code 0, validation exit code 0\n"),
           "incomplete CAE run")
    for path in ("summary.log", "simulation.log"):
        lines = (run / path).read_text().splitlines()
        demand([line for line in lines if line.startswith("PASS ")] ==
               ["PASS surfing_tb (10000 launches)"], f"bad pass marker in {path}")
    vcs = dict(compiler=COMPILER, top="surfing_tb", launches=10000, inputs=inputs["vcs"],
               logs={name: digest(run / name) for name in LOGS})
    version = subprocess.check_output(["yosys", "-V"], text=True).strip()
    return dict(yosys=version, graphs=graphs, vcs=vcs, checks=inputs["checks"],
                proof_sha256=digest(HERE / "prove.py"))


def audit(data):
    graphs = data["graphs"]
    demand(graphs.keys() == WIDTHS.keys(), "wrong graph set")
    for name, cases in [("fa", 14), ("add2", 18), ("mul2", 10), ("dot4", 18), ("tile", 18)]:
        demand(graphs[name] == describe(build(name)) | {"cell_sat_cases": cases},
               f"changed graph {name}")
    inputs = sources(graphs["tile"])
    demand(data["checks"] == inputs["checks"] and data["proof_sha256"] == digest(HERE / "prove.py"),
           "changed generator or proof")
    vcs = data["vcs"]
    demand(vcs["compiler"] == COMPILER and vcs["top"] == "surfing_tb" and
           vcs["launches"] == 10000 and vcs["inputs"] == inputs["vcs"], "changed CAE inputs")
    demand(set(vcs["logs"]) == set(LOGS) and all(
        re.fullmatch("[0-9a-f]{64}", v) for v in vcs["logs"].values()), "invalid CAE digests")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path, metavar="RUN", help="write results from a CAE log directory")
    args = parser.parse_args()
    data = capture(args.capture) if args.capture else json.loads(RESULTS.read_text())
    audit(data)
    if args.capture:
        RESULTS.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    print("PASS surfing arithmetic archive (5 graphs, 10000 functional VCS launches)")
