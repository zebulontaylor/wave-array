#!/usr/bin/env python3
"""Extract the 30 useful lane-zero roots and verify their provenance."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from run import files, verify

ARCHIVE = Path(__file__).with_name("trace.json")
OFFSETS = {
    "D": 134, "N": 134, "P3": 136, "P15": 136, "D3": 137,
    "P5": 139, "D15": 140, "P17": 142, "D255": 143,
    "M3": 145, "D511": 146, "M4": 148, "MAG": 149, "HIT": 149,
    "FIX": 150, "COUNT": 150,
}


def extract(records):
    events = {(tag, int(edge)): int(value, 16)
              for tag, edge, value in (line.split() for line in records)}
    words = []
    for base in (0, 68):
        c = events["C", base+131]
        word = dict(syndromes=f"{events['S', base+70]:075x}",
                    locator=f"{c:040x}", evaluator=f"{events['O', base+131]:038x}",
                    scale=c & 1023, roots=[])
        for i in range(68):
            sample = {tag: events[tag, base+i+edge] for tag, edge in OFFSETS.items()}
            if sample["HIT"]:
                if not (sample["D"] and sample["FIX"] == sample["MAG"] != 0):
                    raise ValueError("missing denominator or correction")
                word["roots"].append(dict(position=8*i, edge=base+i+134, **sample))
        if len(word["roots"]) != 15:
            raise ValueError("expected 15 active roots")
        words.append(word)
    return words


def collect(run):
    summary = (run / "summary.log").read_text()
    for marker in ("PASS fec_products_tb cycles=136", "Regression exit code 0",
                   "Log transfer exit code 0, validation exit code 0"):
        if marker not in summary:
            raise ValueError(f"missing {marker} in {run}")
    hashes = {}
    for manifest in ("inputs.sha256", "checks.sha256"):
        for line in (run / manifest).read_text().splitlines():
            digest, filename = line.split()
            if sha256(Path(filename).read_bytes()).hexdigest() != digest:
                raise ValueError(f"changed source {filename}")
            hashes[filename] = digest
    log = run / "products.log"
    records = files(True)
    verify(log, records)
    return dict(inputs=hashes, records=len(records), words=extract(log.read_text().splitlines()),
                log_sha256=sha256(log.read_bytes()).hexdigest())


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run", type=Path, help="CAE directory containing products.log")
    ap.add_argument("--write", action="store_true", help="replace the compact archive")
    args = ap.parse_args()
    if args.write and not args.run:
        ap.error("--write requires --run")
    if args.run:
        data = collect(args.run)
        if args.write:
            ARCHIVE.write_text(json.dumps(data, indent=2) + "\n")
    saved = json.loads(ARCHIVE.read_text())
    if args.run and data != saved:
        raise ValueError("new CAE results differ from the saved trace")
    records = files(True)
    digest = sha256(("\n".join(records)+"\n").encode()).hexdigest()
    if saved["words"] != extract(records) or saved["records"] != len(records) or saved["log_sha256"] != digest:
        raise ValueError("saved trace does not reproduce from the prescribed errors")
    for filename, digest in saved["inputs"].items():
        if sha256(Path(filename).read_bytes()).hexdigest() != digest:
            raise ValueError(f"changed input {filename}")
    for index, word in enumerate(saved["words"]):
        print("Codeword", index, "scale", word["scale"], "active denominators",
              *(sample["D"] for sample in word["roots"]))


if __name__ == "__main__":
    main()
