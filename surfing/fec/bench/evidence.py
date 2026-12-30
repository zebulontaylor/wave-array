"""Reconstruct independent syndrome, bank and link traces and audit CAE input snapshots."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

import bank
from run import ROOT, contents, expected
from gearbox import vectors

ARCHIVE = Path(__file__).with_suffix(".json")
VERSION = "Y-2026.03_Full64"
EXPECTED_FAILURES = {
    "wave-fec-pulses clip": "incorrect launch width",
    "wave-fec-pair-phase": "FEC_PAIR_GUARD phase outside launch window",
}


def same(label, got, want):
    if got != want:
        raise ValueError(f"{label} expected {want}, got {got}")


def digest(data):
    return sha256(data).hexdigest()


def trace(rows):
    return digest("".join(row + "\n" for row in rows).encode())


def collect(directory, job):
    summary = (directory / "summary.log").read_text().splitlines()
    simulation = (directory / "simulation.log").read_text().splitlines()
    version, = (s for s in summary if s.startswith("VCS "))
    _, compiler, _, top = version.split()
    same("VCS", compiler, VERSION)
    prefixes = ("PASS ", "FEC_")
    if top == "fec_trained_tb":
        prefixes += ("SURF_CONE name=",)
    markers = [s for s in simulation if s.startswith(prefixes)]
    failure = EXPECTED_FAILURES.get(job)
    if failure:
        if any(s.startswith("PASS ") for s in simulation) or not any(s.endswith(failure) for s in simulation):
            raise ValueError(f"{job} must fail with {failure!r}")
        markers = [failure]
    else:
        if len([s for s in markers if s.startswith(f"PASS {top} ")]) != 1:
            raise ValueError(f"expected one complete result for {top}")
    rc, = (int(s.split()[-1]) for s in summary if s.startswith("Regression exit code "))
    same("simulator exit code", rc, 3 if failure else 0)
    validation = "skipped" if failure else "0"
    same("retrieval", summary[-1], f"Log transfer exit code 0, validation exit code {validation}")

    hashes = {}
    for manifest in ("inputs.sha256", "checks.sha256"):
        for line in (directory / manifest).read_text().splitlines():
            want, name = line.split("  ")
            if Path(name).is_absolute() or ".." in Path(name).parts:
                raise ValueError(f"invalid source {name}")
            snapshot = directory / "inputs" / name
            if not snapshot.exists():
                snapshot = directory / Path(name).name
            same(name, digest(snapshot.read_bytes()), want)
            hashes[name] = want
    ignored = {"compile.log", "connect.log", "simulation.log", "summary.log", "version.log"}
    logs = {p.name: digest(p.read_bytes()) for p in directory.glob("*.log") if p.name not in ignored}
    return dict(run=directory.name, top=top, exit_code=rc, markers=markers, inputs=hashes, logs=logs)


def verify(archive, logs=False):
    same("compiler", archive["compiler"], VERSION)
    runs = archive["runs"]
    for job, entry in runs.items():
        if logs:
            actual = collect(ROOT / "build/vcs" / entry["run"], job)
            same(job, actual, entry)
        for name, want in entry["inputs"].items():
            if not name.startswith("build/"):
                same(name, digest((ROOT / name).read_bytes()), want)
        same(job, entry["exit_code"], 3 if job in EXPECTED_FAILURES else 0)
        if job in EXPECTED_FAILURES:
            same(job, entry["markers"], [EXPECTED_FAILURES[job]])

    def fixture(job, filename, text):
        same(job + " " + filename, runs[job]["inputs"]["build/fec/" + filename], digest(text.encode()))

    def output(job, filename, rows):
        same(job + " " + filename, runs[job]["logs"][filename], trace(rows))

    same("encoder data", runs["wave-fec-tx-pulses"]["logs"], runs["wave-fec-tx"]["logs"])
    same("round trip", runs["wave-fec-roundtrip-projected"]["logs"], runs["wave-fec-roundtrip"]["logs"])
    for mode in ("smoke", "full"):
        job = "wave-fec " + mode
        pulse = "wave-fec-pulses " + ("clip" if mode == "smoke" else "full")
        clocks, _, files = contents(mode)
        for filename, text in files.items():
            fixture(job, "bench/" + filename, text)
            if filename != "fec.hex":
                fixture(pulse, "bench/" + filename, text)
        fields = [row.split(" ", 1)[1] for row in files["kernels.hex"].splitlines()]
        output(job, "fec.log", expected(clocks, fields))
    same("timed launches", sorted(runs["wave-fec-pulses full"]["markers"]), sorted([
        f"FEC_RAILS period_ps={period} levels=4,5,9 cycles={len(clocks)}" for period in (420, 720)
    ] + ["FEC_OVERLAP period_ps=420 levels=0,4,8 words=3", f"PASS fec_pulses_tb cycles={len(clocks)}"]))
    inputs = list(bank.clocks())
    fixture("wave-fec-bank", "bench/bank.hex", bank.image(inputs))
    output("wave-fec-bank", "bank.log", bank.expected(inputs))
    for job, delay in (("wave-fec-link", vectors.RX_FIRST), ("wave-fec-striped", 180)):
        stimulus, rows = vectors.fixture(delay)
        fixture(job, "link/link.hex", stimulus)
        output(job, "link.log", rows)
    if "wave-fec-link-projected" in runs:
        from gearbox import projected
        image, rows = projected.fixture()
        fixture("wave-fec-link-projected", "link_projected/link.hex", image)
        output("wave-fec-link-projected", "link.log", rows)
    print(f"PASS {len(runs)} FEC records, regenerated kernel, bank and link digests")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", nargs=2, action="append", metavar=("JOB", "RUN_DIR"))
    parser.add_argument("--logs", action="store_true", help="also rehash the original local CAE runs")
    args = parser.parse_args()
    data = json.loads(ARCHIVE.read_text()) if ARCHIVE.exists() else dict(compiler=VERSION, runs={})
    if args.record:
        for name, directory in args.record:
            data["runs"][name] = collect(Path(directory), name)
    verify(data, args.logs)
    if args.record:
        ARCHIVE.write_text(json.dumps(data, sort_keys=True, indent=2) + "\n")


if __name__ == "__main__":
    main()
