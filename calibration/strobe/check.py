"""Compare every routed strobe edge with its measured setting."""

import argparse
import json
from pathlib import Path

from export import export, presets, READINGS
from prepare import annotation, expected_edges


def check_edges(events, row, period, automatic):
    source = events["S"]
    if not source or len(source) % 2 or (not automatic and len(source) != 32):
        raise ValueError("incomplete source pulse train")
    if period * 500 < max(row["min_high_fs"], row["min_low_fs"]):
        raise ValueError("source half-period is below the SDF pulse floor")
    if any(level != 1 - i % 2 or stamp != source[0][0] + i * period * 500
           for i, (stamp, level) in enumerate(source)):
        raise ValueError("invalid source period or duty cycle")
    worst = 0
    for port, signal in (("launch", "L"), ("capture", "C")):
        edges = events[signal]
        if len(edges) != len(source):
            raise ValueError(f"{port}: missing or extra pulse")
        for i, ((start, level), (stamp, observed)) in enumerate(zip(source, edges)):
            direction = "rise" if level else "fall"
            delay = row[f"{port}_{direction}_fs"]
            error = abs(stamp - start - delay)
            if observed != level or error > 1:
                raise ValueError(f"{port} {direction} {i // 2}: {stamp - start} fs, expected {delay} fs")
            worst = max(worst, error)
    return worst


def check_corner(tag, path, report, setting):
    codes = report["corners"][tag]["codes"]
    events = {}
    groups, launches, worst = 0, 0, 0
    previous, stopped, parked = -1, False, True
    for line in path.read_text().splitlines():
        label, stamp, *args = line.split()
        stamp = int(stamp)
        if stamp < previous:
            raise ValueError(f"{tag}: out-of-order trace")
        previous = stamp
        if label in ("SWEEP", "AUTO"):
            if events:
                worst = max(worst, check_edges(events, codes[code], period, automatic))
            automatic = label == "AUTO"
            if automatic != (groups >= 8) or not parked:
                raise ValueError(f"{tag}: unexpected start")
            if automatic:
                code, period = map(int, args)
                if (period, code) != setting:
                    raise ValueError(f"{tag}: sensor selected the wrong period or strobe")
                stopped, parked = False, False
            else:
                code, period = int(args[0]), 10000
                if code != groups:
                    raise ValueError(f"{tag}: skipped sweep code")
            groups += 1
            events = {"S": [], "L": [], "C": []}
        elif label in ("S", "L", "C"):
            if len(args) != (2 if automatic and label == "L" else 1):
                raise ValueError(f"{tag}: invalid trace row")
            events[label].append((stamp, int(args[0])))
            if automatic and label == "L" and args == ["1", "1"]:
                launches += 1
        elif label == "STOP" and not stopped and not parked:
            stopped = True
        elif label == "PARK" and stopped and not parked:
            parked = True
        else:
            raise ValueError(f"{tag}: unexpected event {line}")
    if groups != 10 or not parked or launches < 2048:
        raise ValueError(f"{tag}: incomplete calibration or restart")
    worst = max(worst, check_edges(events, codes[code], period, automatic))
    period, code = setting
    print(f"PASS {tag} 8 codes, 2 starts, {launches} launches, "
          f"period {period} ps, code {code}, max edge error {worst} fs")


def check(trial, logs):
    table = json.loads((trial / "table.json").read_bytes())
    report = json.loads((trial / "strobe.json").read_bytes())
    if export(trial / "table.json", trial / "strobe.json") != (trial / "wave_strobe_presets.sv").read_text():
        raise ValueError("generated hardware differs from the selected table")
    settings = presets(table, report)
    expected = expected_edges(trial, report, "raw_")
    if expected != json.loads((trial / "sdf.json").read_bytes()):
        raise ValueError("staged edge sums differ from the original SDF")
    for tag, (_, index) in READINGS.items():
        if annotation((trial / f"raw_{tag}.sdf").read_text()) != (trial / f"{tag}.sdf").read_text():
            raise ValueError(f"{tag}: annotation differs from the original SDF")
        check_corner(tag, logs / f"{tag}_events.log", expected, settings[index])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("logs", type=Path)
    args = parser.parse_args()
    try:
        check(args.trial, args.logs)
    except (OSError, KeyError, ValueError, TypeError, IndexError) as error:
        parser.error(str(error))
