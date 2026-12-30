"""Check generated sources and every cycle in the recorded six-stream regression."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path

import generate
import run

REPORT = generate.HERE / "results.json"


def collect(work=None):
    rows = list(run.vectors())
    log = list(run.expectations(rows))
    masks = [int(line.split()[1], 16) for line in log]
    checked = {i: sum((m >> i) & 1 for m in masks) for i in range(6)}
    files = {name: text.encode() for name, text in run.sources(width=8).items()}
    for d in generate.DEPTH:
        files[f"fec_stripe{d}.sv"] = generate.source(d).encode()
    files["fec_fold_tb.sv"] = (generate.HERE / "fec_fold_tb.sv").read_bytes()
    files["fold.log"] = ("\n".join(log) + "\n").encode()
    if work:
        for name, expected in files.items():
            if (work / name).read_bytes() != expected:
                raise ValueError(f"{name} differs from the retrieved run")
        summary = (work / "summary.log").read_text()
        for marker in ("VCS Y-2026.03_Full64  top fec_fold_tb",
                       f"PASS fec_fold_tb frames={checked[5]}",
                       "Regression exit code 0", "Log transfer exit code 0, validation exit code 0"):
            if marker not in summary:
                raise ValueError(f"missing {marker}")
    variants = ["original", "fold2", "fold4"]
    return dict(cycles=len(rows), accepted=sum(v and not r for r, v, _ in rows),
                resets=sum(r for r, _, _ in rows), gaps=sum(not r and not v for r, v, _ in rows),
                streams=[dict(variant=variants[i//2], kernel=["wave", "pipe"][i%2],
                              frames=checked[i], latency=n) for i,n in enumerate(run.LATENCIES)],
                sha256={k: sha256(v).hexdigest() for k,v in files.items()})


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path)
    parser.add_argument("--record", action="store_true")
    args = parser.parse_args()
    if args.record and not args.run:
        parser.error("--record requires --run")
    result = collect(args.run)
    if args.record:
        REPORT.write_text(json.dumps(result, indent=2) + "\n")
    if json.loads(REPORT.read_bytes()) != result:
        raise ValueError("saved regression differs from reference or source")
    print("PASS six FEC stream schedules and arithmetic hashes")
