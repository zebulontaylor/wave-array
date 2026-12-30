"""Compile the registered syndrome chunks into self-checking dual-rail event models."""

import argparse
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pulses.adapter import model
from syndrome.generate import sources

CASES = {"fec4": (40, 10), "fec8": (80, 10), "fec8x30": (80, 300)}


def generate():
    rtl = sources()
    models, report = [], {}
    for name in CASES:
        body = rtl[f"{name}.sv"]
        event, report[name] = model(name+"_wave", body, CASES[name])
        models.append(event)
    return {"cones.sv": "\n".join(models),
            "hashes.json": json.dumps(report, sort_keys=True, indent=2)+"\n"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("build/fec/pulses"))
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        files = generate()
        if not args.check:
            args.out.mkdir(parents=True, exist_ok=True)
        for name, content in files.items():
            path = args.out/name
            if path.is_symlink():
                raise ValueError(f"unexpected symlink {path}")
            if args.check:
                if path.read_text() != content:
                    raise ValueError(f"stale generated file {path}")
            else:
                path.write_text(content)
        for name, row in json.loads(files["hashes.json"]).items():
            print(f"PASS {name} {row['depth']} levels, {sum(row['counts'].values())} cells, "
                  f"graph {row['graph_sha256']}")
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode)
    except (OSError, KeyError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
