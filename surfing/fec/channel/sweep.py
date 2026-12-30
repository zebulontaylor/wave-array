"""Replay the decoder cases and count serial burst placements outside the correction radius."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from channel.cases import LANE_BITS, SEED, groups
from channel.lanes import PAIRED, PCS, SAME_PARITY, addresses
from channel.run import fixture
from reference.rs544 import T


def thresholds(inputs):
    """First over-limit inversion length for each starting bit, allowing a group crossing."""
    # Maintain the largest decodable interval [left, right). The same lane
    # carries different codewords on the far side of a group boundary.
    positions = [(c, pos) for c, pos, _ in addresses(inputs)]
    stream = positions + [(c+4, pos) for c, pos in positions]
    hits = Counter()
    weights = [0] * 8
    right = 0
    for left, outgoing in enumerate(positions):
        while True:
            incoming = stream[right]
            c = incoming[0]
            if hits[incoming] == 0:
                if weights[c] == T:
                    break
                weights[c] += 1
            hits[incoming] += 1
            right += 1
        yield right - left + 1
        hits[outgoing] -= 1
        if not hits[outgoing]:
            weights[outgoing[0]] -= 1


def placement(mux):
    limits = [length for inputs in mux for length in thresholds(inputs)]
    first = min(limits)
    examples = [first-1, first, 300] if mux == PCS else [first-1, first, 526, 564, 600, 601]
    summary = {
        "starts": len(limits),
        "safe_bits": first - 1,
        "max_first_overload_bits": max(limits),
        "overloaded_starts_by_bits": {str(k): sum(v <= k for v in limits)
                                      for k in sorted(set(examples))},
    }
    if mux != PCS:
        # Whole PAM4 decisions begin at even bit indices and can corrupt both bits.
        ui_limits = [(bits + 1)//2 for bits in limits[::2]]
        first_ui = min(ui_limits)
        summary["pam4"] = dict(starts=len(ui_limits), safe_ui=first_ui-1,
                               first_overload_starts=ui_limits.count(first_ui))
    return summary


def dispersed(trials=512):
    """Count overloaded words at fixed Hamming weight, sampling bits without replacement."""
    rng = Random(SEED)
    locations = [(word, pos) for inputs in PAIRED for word, pos, _ in addresses(inputs)]
    result = {}
    for weight in (32, 48, 56, 60, 64, 80):
        bins = [0]*5
        for _ in range(trials):
            damaged = {locations[i] for i in rng.sample(range(8*LANE_BITS), weight)}
            counts = Counter(word for word, pos in damaged)
            bins[sum(count > T for count in counts.values())] += 1
        result[str(weight)] = bins
    return result


def report():
    summary = []
    frames = []
    for name, group, weights in groups():
        frames.append(group)
        bits = sum(mask.bit_count() for mask in group.error)
        summary.append(dict(name=name, bits=bits, symbols=weights, failed=group.failed))
    stimulus, trace = fixture(frames)
    return {
        "seed": SEED,
        "single_lane": {name: placement(mux) for name, mux in
                        (("pcs", PCS), ("paired", PAIRED), ("same_parity", SAME_PARITY))},
        "dispersed_overload_histogram": dispersed(),
        "decoder_cases": summary,
        "stimulus_sha256": sha256(stimulus.encode()).hexdigest(),
        "expected_trace_sha256": sha256(("\n".join(trace)+"\n").encode()).hexdigest(),
    }


def verify_run(results, run):
    count = len(results["decoder_cases"])
    if (run["exit_code"] != 0 or run["markers"] != [f"PASS fec_link_tb frames={count}"]
            or run["inputs"]["build/fec/link/link.hex"] != results["stimulus_sha256"]
            or run["logs"]["link.log"] != results["expected_trace_sha256"]):
        raise ValueError("channel model and archived CAE run differ")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", action="store_true", help="replace the saved model results")
    args = parser.parse_args()
    path = HERE / "results.json"
    results = report()
    evidence = json.loads((HERE.parent/"bench/evidence.json").read_text())
    verify_run(results, evidence["runs"]["wave-fec-channel"])
    if args.record:
        path.write_text(json.dumps(results, indent=2) + "\n")
    elif json.loads(path.read_text()) != results:
        raise SystemExit(f"derived channel results differ from {path}")
    for name, summary in results["single_lane"].items():
        print(name, summary)
    print(f"PASS {len(results['decoder_cases'])} decoder cases and seeded placement counts")
