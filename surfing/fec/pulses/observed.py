"""Test the ideal probe spacing against full-swing windows in a physical training burst."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

PHYSICAL = Path(__file__).resolve().parents[4]/"wave-physical"
sys.path.insert(0, str(PHYSICAL))
from surfing.compile.emit import evaluate
from surfing.fec.activity import observe
from surfing.fec.streams import require


def fit(windows, pitch):
    """Intersect the allowed root phases for probes spaced by a fixed pitch."""
    start = max(a-i*pitch for i, (a, _) in enumerate(windows))
    end = min(b-i*pitch for i, (_, b) in enumerate(windows))
    return dict(pitch_ps=pitch, first_probe_ps=round((start+end)/2, 3),
                common_ps=round(end-start, 3))


def compare(graph, row, pairs):
    """All times include clock-tree insertion and are relative to the source clock."""
    src = row["source"]
    period = src["period_ps"]
    levels = [0]*len(graph["inputs"]) + [n["level"] for n in graph["nodes"]]
    buckets = [[] for _ in range(graph["depth"]+1)]
    require(len(pairs) == len(levels), "wrong number of rail pairs")
    words = src["words"]
    require(0 < row["useful"] <= len(words), "bad training burst")
    for j, word in enumerate(words):
        edge = src["rise_ps"] + period*j
        truth, result = evaluate(graph, word)
        require(result == row["expected"][j], "expected word differs from pulse graph")
        for i, (level, seq) in enumerate(zip(levels, pairs, strict=True)):
            require(len(seq) == len(words), f"wrong pulse count at pair {i}")
            sample = seq[j]
            require(len(sample) == 5, f"no full-swing samples at pair {i}")
            value, rise, fall, start, end = sample
            require(value == truth[i], f"wrong rail at pair {i} word {j}")
            require(rise <= start < end <= fall and (not j or seq[j-1][2] < rise),
                    f"bad interval at pair {i} word {j}")
            if j < row["useful"]:
                buckets[level].append((start-edge, end-edge))
    windows, summary = [], []
    for i, samples in enumerate(buckets):
        lo, hi = max(a for a, _ in samples), min(b for _, b in samples)
        summary.append(dict(level=i, pairs=levels.count(i), last_start_ps=round(lo, 3),
                            first_end_ps=round(hi, 3), common_ps=round(hi-lo, 3),
                            narrowest_ps=round(min(b-a for a, b in samples), 3)))
        windows.append((lo, hi))
    # Fitting a time grid to saved samples cannot change the measured pulses.
    best = max((fit(windows, p) for p in range(1, period)), key=lambda x: x["common_ps"])
    return dict(period_ps=period, step_ps=row["step_ps"], useful=row["useful"],
                checked_pairs=len(pairs)*len(words), levels=summary,
                ideal_pitch=fit(windows, 112), projected_integer_pitch=best)


def load(trial, raw=False):
    base = PHYSICAL/"surfing/fec"
    archive = base/"measurements"/trial
    lock = json.loads((archive/"frozen.json").read_bytes())["training"]
    folder = archive/lock["path"]
    body = (folder/"results.json").read_bytes()
    require(lock["qualified"] and lock["results_sha256"] == sha256(body).hexdigest(),
            "expected a qualified frozen training run")
    row = json.loads(body)
    graph = json.loads((base/row["name"]/"graph.json").read_bytes())
    signature = sha256(json.dumps(graph, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    fit = PHYSICAL.parent/"wave-eda/surfing/transfer/fec"/trial/"fit.json"
    trained = json.loads(fit.read_bytes())
    require(row["graph_sha256"] == trained["timing"]["graph_sha256"] == signature
            and row["samples_sha256"] == trained["samples_sha256"]
            and row["deck_sha256"] == trained["deck_sha256"]
            and row["passed"] and trained["verdict"] == "pass", "different or failed profile")
    events = json.loads((folder/"activity.json").read_bytes())
    if raw:
        run = PHYSICAL/"build/surfing/fec/spice"/trial/"registered"/lock["path"]
        require(row["deck_sha256"] == sha256((run/"run.sp").read_bytes()).hexdigest(), "different deck")
        require(observe(graph, row, run/"trace.raw") == events, "different pulse samples")
    report = compare(graph, row, events["pairs"])
    timing = trained["timing"]
    pulse_windows = [timing["tx_ps"]] + [s["pulse_ps"] for s in timing["levels"]]
    for level, (a, b) in zip(report["levels"], pulse_windows, strict=True):
        mid = (a+b)//2
        level["event_mid_ps"] = mid
        level["full_swing_margin_ps"] = round(min(mid-level["last_start_ps"],
                                                   level["first_end_ps"]-mid), 3)
    return dict(graph_sha256=signature, samples_sha256=row["samples_sha256"],
                deck_sha256=row["deck_sha256"], data_phase_ps=row["data_offset_ps"], **report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", choices=("estimated4", "coupled4", "coupled8",
                                          "estimatedPow3", "estimatedPow15"))
    parser.add_argument("--raw", action="store_true", help="also compare the local raw SPICE trace")
    args = parser.parse_args()
    try:
        print(json.dumps(load(args.trial, args.raw), indent=2, sort_keys=True))
    except (OSError, KeyError, ValueError) as error:
        parser.error(str(error))
