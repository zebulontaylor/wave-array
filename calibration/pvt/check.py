"""Compare the controller's packed rows and SAT reference with the sensor table."""

import argparse
import json
from pathlib import Path
import re
import subprocess


HERE = Path(__file__).resolve().parent
PRESETS = HERE.parents[2] / "wave-eda/calibration/pvt"


def verify_table(table):
    """Reject missing, duplicated or changed clock codes and capture histories."""
    if table["reference_ps"] != 10000 or table["hold_cycles"] != 13:
        raise ValueError("expected a 10 ns reference and 13 clocks per level")
    rows, histories = [], []
    for entry in table["entries"]:
        counts, code = entry["counts"], entry["clk_code"]
        if (len(counts) != 4 or sorted(counts) != counts or
                any(type(x) is not int or not 1 <= x <= 10 for x in counts) or
                type(code) is not int or not 1 <= code <= 15):
            raise ValueError(f"invalid code {code} or tap indices {counts}")
        rows.append(f"{code:x}_" + "".join(f"{k:x}" for k in counts))
        samples = [sum(1 << i for i, k in enumerate(counts) if k <= t) for t in range(1, 11)]
        histories.append(("".join(f"{sample:x}" for sample in samples), str(code)))
    if (not rows or len(rows) != len({x for x, _ in histories}) or
            len(rows) != len({code for _, code in histories})):
        raise ValueError("empty or ambiguous capture history table")

    source = (HERE / "pvt_decode.sv").read_text()
    packed = re.search(r"parameter\s+PRESETS\s*=\s*\{([^}]+)\}", source)
    if not packed or sorted(x.strip() for x in packed[1].split(",")) != sorted(
            "20'h" + r for r in rows):
        raise ValueError("pvt_decode.PRESETS differs from the sensor table")
    oracle = (HERE / "formal.sv").read_text()
    expected = re.findall(r"40'h([0-9a-f]{10}):\s+expected = (\d+);", oracle)
    if sorted(histories) != sorted(expected):
        raise ValueError("formal reference histories differ from the sensor table")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("table", type=Path, nargs="*",
                        default=[PRESETS / "table.json", PRESETS / "binary_dot.json"])
    parser.add_argument("--formal", action="store_true", help="run the bounded Yosys proofs")
    args = parser.parse_args()
    for path in args.table:
        data = json.loads(path.read_text())
        verify_table(data)
        print(f"PASS {len(data['entries'])} preset rows match {path}", flush=True)
    if args.formal:
        subprocess.run(["yosys", "-s", "check.ys"], check=True, cwd=HERE)
