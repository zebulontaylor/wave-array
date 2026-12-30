"""Bound the shifted-clock inverter and the capture-to-retimer path in TT Liberty."""

import argparse
from hashlib import sha256
import json
from math import ceil, floor
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
PHYSICAL = HERE.parents[3]/"wave-physical"
sys.path.insert(0, str(PHYSICAL))
from surfing.registered_pvt.limits import capture
from surfing.readout.distribution import interpolate


def values(body, key):
    text = re.search(rf"{key}\((.*?)\);", body, re.S)[1]
    return [float(x)*1000 for x in re.findall(r"-?\d+\.\d+", text)]


def bounds(cell, key, body, slew, load):
    """Bilinear extrema lie at clipped cell corners, including internal breakpoints."""
    def points(axis, region):
        return [*region, *(v for v in axis if region[0] < v < region[1])]

    pairs = [interpolate(cell, key, x, y)
             for x in points(values(body, "index_1"), slew)
             for y in points(values(body, "index_2"), load)]
    return [floor(min(pairs)), ceil(max(pairs))]


def characterize(directory):
    reference = json.loads((PHYSICAL/"surfing/sync/limits.json").read_bytes())["tt"]
    raw = (directory/reference["file"]).read_bytes()
    if sha256(raw).hexdigest() != reference["sha256"]:
        raise ValueError("expected pinned SKY130 HD TT library")
    lib = raw.decode()
    result = dict(file=reference["file"], sha256=reference["sha256"])
    for name, load in (("clkinv_4", [6, 20]), ("dfxtp_1", [1, 6])):
        cell = lib.split(f'cell ("sky130_fd_sc_hd__{name}") {{')[1].split("\n    cell (")[0]
        tables = dict(input_slew_ps=[10, 60], load_ff=load)
        for key, template, body in re.findall(
                r'(cell_rise|cell_fall|rise_transition|fall_transition) \("([^"]+)"\) \{([^}]+)\}', cell):
            axes = lib.split(f'lu_table_template ("{template}") {{')[1].split("}", 1)[0]
            if re.findall(r'variable_\d+ : "(\w+)"', axes) != [
                    "input_net_transition", "total_output_net_capacitance"]:
                raise ValueError("unexpected table axes")
            if key in tables:
                raise ValueError("ambiguous clock arc")
            tables[key] = bounds(cell, key, body, tables["input_slew_ps"], load)
        if len(tables) != 6:
            raise ValueError("missing timing arc")
        result[name] = tables
    result["retime"] = capture("tt", [10, 140], [10, 60], 1506, 1)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("library", type=Path, help="directory containing the TT Liberty file")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = characterize(args.library)
    if args.out:
        args.out.write_text(json.dumps(result, indent=2, sort_keys=True)+"\n")
    elif result != json.loads((HERE/"clock_tables.json").read_bytes()):
        raise SystemExit("changed Liberty data")
    print("PASS TT clock and capture tables")
