"""Check the encoder feedback projection against the receiver's frozen clock period."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pulses.projected import PROFILES, margins, profile, render, require_positive
from encoder.generate import maps


def generate(dump_graph=False):
    _, reference = profile(950)
    event = json.loads((PROFILES/"tail950.json").read_bytes())
    plan, timing = event["probe_plan"], event["event_model"]
    trial, = plan["trials"]
    key = sha256(json.dumps(plan, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    if (not timing or event["plan_sha256"] != key or event["period_ps"] != 950
            or trial["period_ps"] != 950 or event["capture_root_ps"] != 1900
            or plan["graph_sha256"] != timing["graph_sha256"]
            or plan["syndrome_plan_sha256"] != reference["projection_sha256"]):
        raise ValueError("inconsistent tail projection")
    scores = margins(trial)
    require_positive(scores)
    top = "fec_tx_tail_wave"
    model, info, graph = render(top, maps(), (80, 140), timing, 950)
    # The ordinary encoder file still supplies the pipelined comparison and
    # the independently clocked head. Export only the alternate tail here.
    model = model.split("module fec_tx_tail_pipe(")[0]
    model = model.replace("module fec_tx_tail_wave(", "module fec_tx_tail_registered(")
    if model.count("module fec_tx_tail_registered(") != 1:
        raise ValueError("missing encoder pulse wrapper")
    info.update(projection_sha256=key, period_ps=950, latency=2, high_ps=reference["high_ps"],
                margins_ps=scores, event_sha256=sha256(model.encode()).hexdigest())
    files = {"projected_tx.sv": model,
             "projected_tx.json": json.dumps(info, sort_keys=True, indent=2)+"\n"}
    if dump_graph:
        files[top+".json"] = json.dumps(graph, separators=(",", ":"), sort_keys=True)+"\n"
    return files


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("build/fec/pulses"))
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--dump-graph", action="store_true")
    args = parser.parse_args()
    try:
        files = generate(args.dump_graph)
        if not args.check:
            args.out.mkdir(parents=True, exist_ok=True)
        for name, body in files.items():
            path = args.out/name
            if path.is_symlink():
                raise ValueError(f"unexpected symlink {path}")
            if args.check:
                if path.read_text() != body:
                    raise ValueError(f"stale generated file {path}")
            else:
                path.write_text(body)
        print("PASS projected feedback tail at 950 ps")
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode)
    except (OSError, KeyError, ValueError) as error:
        parser.error(str(error))
