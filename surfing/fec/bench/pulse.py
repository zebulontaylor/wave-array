"""Generate FEC pulse models and bind both timed trials to the RTL stimulus."""

import argparse
import json
from pathlib import Path
import subprocess
import sys

from run import BUILD, ROOT, compare, contents


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mode", required=True, choices=("smoke", "full", "clip"))
    choice = p.add_mutually_exclusive_group(required=True)
    choice.add_argument("--generate", action="store_true")
    choice.add_argument("--check", type=Path)
    args = p.parse_args()
    clocks, _, files = contents("smoke" if args.mode == "clip" else args.mode)
    cmd = [sys.executable, "-B", "surfing/fec/pulses/emit.py", "--out", "build/fec/pulses"]
    subprocess.run([*cmd, *(["--check"] if args.check else [])], cwd=ROOT, check=True)
    if args.generate:
        BUILD.mkdir(parents=True, exist_ok=True)
        for key in ("kernels.hex", "plan.json"):
            (BUILD / key).write_text(files[key])
        return
    if args.mode == "clip":
        raise ValueError("expected an incorrect launch width failure")
    for key in ("kernels.hex", "plan.json"):
        if (args.check / key).read_bytes() != files[key].encode():
            raise ValueError(f"stale {key}")
    info = json.loads((args.check / "hashes.json").read_text())
    depths = ",".join(str(info[name]["depth"]) for name in ("fec4", "fec8", "fec8x30"))
    lines = (args.check / "simulation.log").read_text().splitlines()
    rows = [f"FEC_RAILS period_ps={ps} levels={depths} cycles={len(clocks)}" for ps in (420, 720)]
    rows += ["FEC_OVERLAP period_ps=420 levels=0,4,8 words=3", f"PASS fec_pulses_tb cycles={len(clocks)}"]
    compare(sorted(rows), sorted(x for x in lines if x.startswith(("FEC_", "PASS "))))
    print(f"PASS wave-fec-pulses {args.mode} {len(clocks)} launches per kernel at 420 and 720 ps")


if __name__ == "__main__":
    main()
