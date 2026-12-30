"""Bind a two-cycle sensor program to a routed wave_strobe."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys


READINGS = {"ff": (3, 1), "tt": (1, 2), "ss": (0, 3)}
PHYSICAL = Path(__file__).resolve().parents[3] / "wave-physical"


def presets(table, strobe=None):
    """Return the three source settings in clock-code order."""
    step = table["step_ps"]
    if (table["feasible"] is not True or table["errors"] or table["reference_ps"] != 10000
            or table["sensor_bits"] != 2 or table["hold_cycles"] != 8
            or table["capture_cycles"] != 2 or len(table["entries"]) != 3
            or type(step) is not int or not 2 <= step <= 25600 or step % 2):
        raise ValueError("expected a feasible two-cycle program for the two-tap 10 ns sensor")
    settings = {}
    for row in table["entries"]:
        tag = row["tag"]
        reading, index = READINGS[tag]
        period, code, phase = row["period_ps"], row["code"], row["phase_ps"]
        values = (period, code, phase, row["lo"], row["hi"], row["clk_code"])
        if (any(type(n) is not int for n in values) or index in settings
                or (row["lo"], row["hi"], row["clk_code"]) != (reading, reading, index)
                or not 0 < period <= 25600 or period % step or not 0 <= code < 8
                or 2 * abs(phase) >= period):
            raise ValueError(f"{tag}: invalid reading, period, phase or strobe code")
        point = table["scenarios"][tag]["point"]
        if (any(point[k] != row[k] for k in ("period_ps", "phase_ps", "code"))
                or point["margin_fs"] < 1000 * table["margin_ps"]
                or min(point["margins_fs"].values()) != point["margin_fs"]):
            raise ValueError(f"{tag}: setting differs from the passing measured point")
        if strobe is None:
            if point["passed"] is not True or table["scenarios"][tag]["codes"][code]["point"] != point:
                raise ValueError(f"{tag}: missing integrated timing for code {code}")
        else:
            measurement = strobe["corners"][tag]["codes"][code]
            if measurement["code"] != code or measurement["phase_ps"] != phase:
                raise ValueError(f"{tag}: setting differs from the measured strobe")
        settings[index] = (period, code)
    if not settings[1][0] < settings[2][0] < settings[3][0]:
        raise ValueError("periods must increase with clock code")
    return settings


def export(table_path, strobe_path):
    """Bind a standalone strobe report or an integrated routed netlist."""
    table = json.loads(Path(table_path).read_bytes())
    raw = Path(strobe_path).read_bytes()
    integrated = table.get("integrated") is True
    key = "routed.v" if integrated else "strobe.json"
    if table["sha256"][key] != sha256(raw).hexdigest():
        raise ValueError(f"{key} changed since selection")
    settings = presets(table, None if integrated else json.loads(raw))
    rows = ",\n".join(
        f"        .PRESET{i}({{15'd{period}, 3'd{code}}})"
        for i, (period, code) in sorted(settings.items())
    )
    if integrated:
        sys.path.insert(0, str(PHYSICAL))
        from strobe.integrate.drain import bounds

        windows = [bounds(table, strobe_path, tag) for tag in READINGS]
        if any(w["sample_after_ps"] >= w["sample_before_ps"] or w["drain_cycles"] > 4
               for w in windows):
            raise ValueError("no output sampling window or insufficient drain for the integrated route")
        if any(w["drain_cycles"] == 4 for w in windows):
            rows += ",\n        .EXTRA_DRAIN(1)"
    clock = "launch_clk" if integrated else "source_clk"
    outputs = "" if integrated else ",\n    output logic        launch_clk, capture_clk"
    instance = "" if integrated else (
        "    wave_strobe strobe (.clk(source_clk), .code(strobe_code), .launch_clk, .capture_clk);\n"
    )
    return f"""`timescale 1ns/1ps

module wave_strobe_presets (
    input  logic        ref_clk, rst, recalibrate,
    input  logic [1:0]  taps,
    input  logic        {clock}, source_parked, source_locked,
    output logic        probe, run, launch_enable, drained, fault,
    output logic        source_req,
    output logic [14:0] period_ps,
    output logic [2:0]  strobe_code{outputs}
);
    wave_strobe_control #(
{rows}
    ) control (.*);
{instance}endmodule
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("table", type=Path, help="sensor-indexed programmable or integrated table")
    parser.add_argument("strobe", type=Path, help="strobe results.json or integrated routed.v")
    args = parser.parse_args()
    try:
        print(export(args.table, args.strobe), end="")
    except (OSError, KeyError, ValueError, TypeError, IndexError) as error:
        parser.error(str(error))
