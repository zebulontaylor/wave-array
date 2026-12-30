"""Apply graph-specific pulse and assist times to a short registered receiver trial."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

FEC = Path(__file__).resolve().parents[1]
ROOT = FEC.parents[2]
PROFILES = ROOT/"wave-eda/surfing/transfer/fec"
RENDERER = ROOT/"wave-rv32/surfing"
sys.path.insert(0, str(FEC))
from pulses.adapter import Region, build, digest
sys.path[:0] = [str(RENDERER/"cones"), str(RENDERER/"exec")]
from model import checked, timed
from eval.generate import chien
from syndrome.generate import sources


def margins(assessment):
    """Require positive internal, spacer, reset and capture margins at both stresses."""
    result = {}
    for stress in ("0", "0.05"):
        row = assessment["stress"][stress]
        internal = row["internal"]
        capture = row["capture"]["2"]
        values = {k: internal[k] for k in ("width_ps", "gap_ps", "input_gap_ps",
                                            "overlap_ps", "reset_margin_ps")}
        values.update({k: capture[k] for k in ("high_ps", "low_ps", "setup_ps", "hold_ps")})
        if capture["minimum_ps"] != min(values.values()):
            raise ValueError("inconsistent minimum margin")
        result[stress] = values
    return result


def require_positive(rows):
    failed = [f"{stress} {name}={value}" for stress, sample in rows.items()
              for name, value in sample.items() if value <= 0]
    if failed:
        raise ValueError("projection rejected " + ", ".join(failed))


def profile(period):
    body = (PROFILES/"plan.json").read_bytes()
    plan = json.loads(body)
    event = json.loads((PROFILES/f"event{period}.json").read_bytes())
    if (event["plan_sha256"] != sha256(body.strip()).hexdigest()
            or event["period_ps"] != period or event["capture_root_ps"] != 2*period):
        raise ValueError("projection and training plan disagree")
    trial, = [t for t in plan["trials"] if t["period_ps"] == period]
    tested = margins(trial)
    require_positive(tested)
    p = event["event_model"]
    if not p or p["graph_sha256"] != plan["graph_sha256"] or plan["k2_test_ps"] != period:
        raise ValueError("unselected period or missing event profile")
    return p, dict(projection_sha256=event["plan_sha256"], margins_ps=tested,
                   training_words=plan["prefix_length"], high_ps=plan["high_ps"],
                   tx_assumption=plan["tx_aperture"])


def render(top, body, widths, event, period):
    """Bind the profile to an independently recompiled and checked registered map."""
    if event["period_ps"] != period or event["latency"] != 2:
        raise ValueError(f"{top} requires k2 at {period} ps")
    with tempfile.TemporaryDirectory() as temp:
        source = Path(temp)/(top+".sv")
        source.write_text(body)
        manifest = Path(temp)/"manifest.json"
        manifest.write_text(json.dumps(dict(top=top, clock="clk", launch=["data"], capture=["result"])))
        region = Region.read(manifest, [source], allow_bypass=True)
        graph, proof = build(region, mapper="linear", scheduler="relay", score="cells",
                             duplicate=True, report=Path(temp)/"mapping.json")
    ni, no = widths
    if (region.launch != [f"data[{i}]" for i in range(ni)] or
            region.capture != [f"result[{i}]" for i in range(no)]):
        raise ValueError("unexpected packed interface")
    checked(graph, event)
    model = timed(region, graph, event)
    # Present X to the caller for an uninitialized source. The event model
    # transmits a zero word for that slot to keep internal rails observable.
    wrapper = f"""
module {top}(input wire clk, input wire [{ni-1}:0] data, output wire [{no-1}:0] result);
    wire launched = !$isunknown(data);
    wire valid;
    wire [{no-1}:0] decoded;
    {top}_exec dut(.clk, .reset(1'b0), .launch(launched), .data,
                    .valid, .result(decoded));
    assign result = valid ? decoded : 'x;
endmodule
"""
    pipe = "module " + top.removesuffix("_wave") + "_pipe("
    if body.count(pipe) != 1:
        raise ValueError("missing registered companion")
    rtl = "\n".join((model, wrapper, body[body.index(pipe):]))
    info = dict(graph_sha256=digest(graph), proof=proof, cells=len(graph["nodes"]),
                event_sha256=sha256(rtl.encode()).hexdigest(), depth=graph["depth"],
                receiver_ps=event["receiver_ps"], tx_ps=event["tx_ps"],
                levels=event["levels"], source=event["source"])
    return rtl, info, graph


def generate(period, dump_graphs=False):
    syndrome, report = profile(period)
    event = json.loads((PROFILES/f"chien{period}.json").read_bytes())
    plan = event["probe_plan"]
    trial, = plan["trials"]
    model = event["event_model"]
    key = sha256(json.dumps(plan, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    if (not model or event["plan_sha256"] != key or event["period_ps"] != period
            or trial["period_ps"] != period or event["capture_root_ps"] != 2*period
            or plan["graph_sha256"] != model["graph_sha256"]
            or plan["syndrome_plan_sha256"] != report["projection_sha256"]):
        raise ValueError("inconsistent Chien forecast")
    stress = margins(trial)
    require_positive(stress)
    files, modules = {}, []
    info = dict(period_ps=period, high_ps=report.pop("high_ps"), latency=2)
    for top, body, widths, timing, metadata in (
            ("fec8x30_wave", sources()["fec8x30.sv"], (80, 300), syndrome, report),
            ("fec_chien_wave", chien(), (310, 240), model,
             dict(projection_sha256=key, margins_ps=stress))):
        text, details, graph = render(top, body, widths, timing, period)
        modules.append(text)
        info[top] = dict(details, **metadata)
        if dump_graphs:
            files[top+".json"] = json.dumps(graph, separators=(",", ":"), sort_keys=True)+"\n"
    return dict(files, **{"projected.sv": "\n".join(modules),
                          "projected.json": json.dumps(info, indent=2, sort_keys=True)+"\n"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("build/fec/pulses"))
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--dump-graphs", action="store_true")
    parser.add_argument("--period-ps", type=int, default=950, choices=(720, 950))
    args = parser.parse_args()
    try:
        files = generate(args.period_ps, args.dump_graphs)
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
        info = json.loads(files["projected.json"])
        for name in ("fec8x30_wave", "fec_chien_wave"):
            row = info[name]
            minimum = min(row["margins_ps"]["0.05"].values())
            print(f"PASS {name} projected period {args.period_ps} ps, "
                  f"median receiver {row['receiver_ps']} ps, smallest margin {minimum} ps")
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode)
    except (OSError, KeyError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
