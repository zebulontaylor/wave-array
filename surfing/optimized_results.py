#!/usr/bin/env python3
"""Check saved alternative schedules against the settled CAE regressions."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from archive import COMPILER, HERE, LOGS, SOURCES, digest
from graph import ROOT, verilog
from optimized import VARIANTS, bind_inputs, build
from prove import coefficients, demand

RESULTS = HERE / "optimized.json"
GENERATORS = ("surfing/graph.py", "surfing/optimized.py", "surfing/prove.py")


def describe(name, variant):
    g = build(name, variant)
    raw = json.dumps(g, separators=(",", ":")) + "\n"
    model = verilog(bind_inputs(g))
    levels = Counter(n["level"] for n in g["nodes"])
    return dict(cells=len(g["nodes"]), depth=g["depth"], levels=list(levels.values()),
                ops=dict(Counter(n["op"] for n in g["nodes"])),
                terms=len(coefficients(bind_inputs(g, proof=True))),
                graph_sha256=sha256(raw.encode()).hexdigest(),
                sv_sha256=sha256(model.encode()).hexdigest())


def record(variant, run):
    graphs = {name: describe(name, variant) for name in ("dot4", "tile")}
    prefix = f"build/surfing/optimized/{variant}/tile"
    checks = {p: digest(ROOT / p) for p in GENERATORS}
    inputs = {p: digest(ROOT / p) for p in SOURCES}
    checks[prefix + ".json"] = graphs["tile"]["graph_sha256"]
    inputs[prefix + ".sv"] = graphs["tile"]["sv_sha256"]
    for file, hashes in (("checks.sha256", checks), ("inputs.sha256", inputs)):
        lines = (run / file).read_text().splitlines()
        demand(sorted(lines) == sorted(f"{v}  {k}" for k, v in hashes.items()), f"changed {file}")
    for ext, hashes in ((".sv", inputs), (".json", checks)):
        demand(digest(run / ("tile" + ext)) == hashes[prefix + ext], "wrong CAE snapshot")
    summary = (run / "summary.log").read_text()
    demand(f"VCS {COMPILER}  top surfing_tb" in summary and
           f"Compiler version = VCS {COMPILER}" in (run / "version.log").read_text(),
           "wrong VCS build or bench")
    demand(summary.endswith("Regression exit code 0\nLog transfer exit code 0, validation exit code 0\n"),
           "incomplete CAE run")
    for path in ("simulation.log", "summary.log"):
        lines = (run / path).read_text().splitlines()
        demand([s for s in lines if s.startswith("PASS ")] == ["PASS surfing_tb (10000 launches)"],
               "missing or repeated pass marker")
    return graphs | dict(logs={p: digest(run / p) for p in LOGS})


def sources():
    return {p: digest(ROOT / p) for p in (*GENERATORS, *SOURCES)}


def audit(data):
    demand(data["compiler"] == COMPILER and data["launches"] == 10000, "wrong regression")
    demand(data["sources"] == sources(), "changed source")
    for variant in VARIANTS:
        for name in ("dot4", "tile"):
            demand(data[variant][name] == describe(name, variant), f"changed {variant} {name}")
        logs = data[variant]["logs"]
        demand(set(logs) == set(LOGS) and all(re.fullmatch("[0-9a-f]{64}", h)
                                              for h in logs.values()), "invalid log digest")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path, nargs=3, metavar=("STAGGERED", "FANOUT", "FUSED"))
    args = parser.parse_args()
    if args.capture:
        data = dict(compiler=COMPILER, launches=10000, sources=sources())
        for variant, run in zip(VARIANTS, args.capture, strict=True):
            data[variant] = record(variant, run)
        audit(data)
        RESULTS.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    else:
        audit(json.loads(RESULTS.read_text()))
    print("PASS alternative schedules (3 tiles, 10000 settled launches each)")
