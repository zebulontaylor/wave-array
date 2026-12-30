#!/usr/bin/env python3
"""Check the active cube result through the receiver and preserve the fault comparison."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path

from active import HERE, stimulus


def digest(data):
    return sha256(data).hexdigest()


def evidence(profile, records):
    image, expected = stimulus(3, profile)
    if records != expected:
        raise ValueError("decoder trace differs from the generated error and fault sequence")
    fields = [int(x) for x in image.splitlines()[0].split()]
    cycles, period, high, extra, capture, fault, good, upset = fields
    if capture + 136 != fault:
        raise ValueError("wrong repeated-word alignment")
    logs = {(tag, int(edge)): int(value,16)
            for tag,edge,value in (line.split() for line in records)}
    cases = []
    for index in range(3):
        b = 68*index
        returned = logs["R", b+222+extra]
        correction = logs["F", b+150+extra]
        cases.append(dict(
            denominator_edge=b+134, denominator=logs["D", b+134],
            product_edge=b+capture, product=logs["P", b+capture],
            correction_edge=b+150+extra, first_beat_roots=correction>>80,
            first_symbol_correction=correction & 1023,
            first_output_edge=b+222+extra, failed=bool(returned >> 85),
            corrected=(returned >> 81) & 15, first_symbol=returned & 1023))
    if cases[0]["product"] != good or cases[2]["product"] != upset or good ^ upset != 1:
        raise ValueError("incorrect injection or capture")
    if cases[0]["first_symbol_correction"] == cases[2]["first_symbol_correction"]:
        raise ValueError("power error did not reach the correction bus")
    if [w["failed"] for w in cases] != [False,False,True]:
        raise ValueError("incorrect receiver failure policy")
    return dict(
        top=profile["top"], timing_source=profile["source"], graph_sha256=profile["graph_sha256"],
        cycles=cycles, period_ps=period, high_ps=high, latency=profile["latency"],
        observations=len(records), model_sha256=profile["model_sha256"],
        eval_sha256=profile["eval_sha256"], inputs_sha256=digest(image.encode()),
        log_sha256=digest(("\n".join(records)+"\n").encode()), words=cases)


def collect(path):
    profile = json.loads((path / "profile.json").read_text())
    rows = (path / "products_rx.log").read_text().splitlines()
    data = evidence(profile, rows)
    summary = (path / "summary.log").read_text()
    for marker in (f"PASS fec_products_rx_tb cycles={data['cycles']}",
                   "Regression exit code 0", "Log transfer exit code 0, validation exit code 0"):
        if marker not in summary:
            raise ValueError(f"missing {marker}")
    for key, name in (("model","fec_pow3.sv"), ("eval","fec_eval.sv"),
                      ("inputs","products.hex"), ("log","products_rx.log")):
        if digest((path/name).read_bytes()) != data[key+"_sha256"]:
            raise ValueError(f"stale {name}")
    return data


def main():
    ap = ArgumentParser(description=__doc__)
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    data = collect(args.run)
    nominal = json.loads((args.run / "profile.json").read_text())["nominal"]
    output = HERE / ("active.json" if nominal else "trained.json")
    if args.write:
        output.write_text(json.dumps(data, indent=2)+"\n")
    if data != json.loads(output.read_text()):
        raise ValueError(f"different results from {output}")
    print("Verified", data["observations"], "observations against", output)


if __name__ == "__main__":
    main()
