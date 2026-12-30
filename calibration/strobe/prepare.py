"""Stage the routed strobe and sensor with the generated controller for CAE."""

import argparse
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import sys

from export import export


HERE = Path(__file__).resolve().parent
PHYSICAL = HERE.parents[2] / "wave-physical"
sys.path.insert(0, str(PHYSICAL))
from closedloop.prepare import models
from sensor.check import check as check_sensor
from strobe.check import check as check_strobe
from strobe.sdf import delays, edges


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def annotation(text):
    """Include each output wire in its final buffer arc for VCS annotation."""
    for port in ("launch", "capture"):
        wire, = re.findall(rf"^    \(INTERCONNECT {port}/X {port}_clk (.*)\)\n", text, re.M)
        text = text.replace(f"    (INTERCONNECT {port}/X {port}_clk {wire})\n", "")
        head, body = text.split(f"  (INSTANCE {port})\n")
        arc = re.search(r"^    \(IOPATH A X (.*)\)$", body, re.M)
        # OpenSTA emits two min:typ:max triples in ns for both arcs.
        def triples(value):
            terms = re.fullmatch(r"\(([^)]+)\) \(([^)]+)\)", value)
            return [Decimal(n) for group in terms.groups() for n in group.split(":")]

        values = [a + b for a, b in zip(triples(arc[1]), triples(wire), strict=True)]
        if len(values) != 6:
            raise ValueError("expected rise and fall delay triples")
        folded = " ".join("(" + ":".join(f"{v:.6f}" for v in values[i:i+3]) + ")" for i in (0, 3))
        body = body[:arc.start(1)] + folded + body[arc.end(1):]
        text = head + f"  (INSTANCE {port})\n" + body
    return text


def expected_edges(folder, report, prefix=""):
    """Follow each selected path in the original SDF, including output wires."""
    corners = {}
    for tag, corner in report["corners"].items():
        file = folder / f"{prefix}{tag}.sdf"
        if digest(file) != report["sha256"][f"{tag}.sdf"]:
            raise ValueError(f"stale input {file}")
        wires, arcs = delays(file.read_text())
        corners[tag] = {"codes": [edges(wires, arcs, row) for row in corner["codes"]]}
    return {"corners": corners}


def prepare(table, strobe, sensor, name):
    if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", name):
        raise ValueError("expected a fresh trial name under build/gate")
    program = json.loads(table.read_bytes())
    reports = [json.loads((folder / "results.json").read_bytes()) for folder in (strobe, sensor)]
    macro, monitor = reports
    check_strobe(macro)
    check_sensor(monitor)
    if digest(sensor / "results.json") != program["sha256"]["sensor.json"]:
        raise ValueError("sensor report changed since selection")
    for lib, checksum in monitor["sha256"].items():
        if lib.endswith(".lib") and macro["sha256"][lib] != checksum:
            raise ValueError(f"mismatched library {lib}")
    sensor_gate = sensor / "gate"
    inputs = ("routed.v", "cells.v", "ff.sdf", "tt.sdf", "ss.sdf")
    for folder, report in ((strobe, macro), (sensor_gate, monitor)):
        for file in inputs:
            if digest(folder / file) != report["sha256"][file]:
                raise ValueError(f"stale input {folder / file}")

    top = export(table, strobe / "results.json")
    expected = expected_edges(strobe, macro)
    bench = (HERE / "wave_strobe_tb.sv").read_text().replace("@TRIAL@", name)
    out = PHYSICAL / "build/gate" / name
    out.mkdir()
    # Both exporters model clkbuf_4 identically. Normalize the parentheses
    # before checking for conflicting definitions in the combined library.
    cells = out / "cells.v"
    cells.write_text((strobe / "cells.v").read_text().replace("assign X = A;", "assign X = (A);"))
    cells.write_text(models([cells, sensor_gate / "cells.v"]))
    files = {
        "routed.v": strobe / "routed.v", "sensor.v": sensor_gate / "routed.v",
        "strobe.json": strobe / "results.json", "sensor.json": sensor / "results.json",
        "table.json": table, "wave_clock.sv": HERE.parent / "wave_clock.sv",
        "wave_strobe_control.sv": HERE / "wave_strobe_control.sv",
    }
    for tag in ("ff", "tt", "ss"):
        source = strobe / f"{tag}.sdf"
        (out / source.name).write_text(annotation(source.read_text()))
        files[f"raw_{tag}.sdf"] = source
        files[f"sensor_{tag}.sdf"] = sensor_gate / f"{tag}.sdf"
    for dest, src in files.items():
        shutil.copyfile(src, out / dest)
    (out / "wave_strobe_presets.sv").write_text(top)
    (out / "wave_strobe_tb.sv").write_text(bench)
    (out / "sdf.json").write_text(json.dumps(expected, indent=2) + "\n")
    manifest = {"sha256": {p.name: digest(p) for p in sorted(out.iterdir())}}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("table", type=Path)
    parser.add_argument("strobe", type=Path, help="build/strobe/NAME")
    parser.add_argument("sensor", type=Path, help="build/sensor/NAME")
    parser.add_argument("name", help="new name under build/gate")
    args = parser.parse_args()
    try:
        print(prepare(**vars(args)))
    except (OSError, KeyError, ValueError, TypeError, IndexError) as error:
        parser.error(str(error))
