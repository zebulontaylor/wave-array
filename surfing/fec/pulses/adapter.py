"""Turn a registered affine data-to-result map into a monitored pulse network."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import tempfile

HERE = Path(__file__).resolve().parent
EDA = HERE.parents[3] / "wave-eda"
sys.path.insert(0, str(EDA))
from surfing.defer import Timing, schedule
from surfing.defer.monitored import pulses
from surfing.lower import Region
from surfing.lower.pipeline import build, digest

NOMINAL = Timing(period_ps=720, width_ps=270, pitch_ps=112, stable_ps=680, guard_ps=20)
DENSE_PS = 420


def lower(top, body, widths):
    """Check the registered RTL and prove the chosen affine map before emitting rails."""
    if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*_wave", top):
        raise ValueError("expected a plain module identifier ending in _wave")
    ni, no = widths
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / f"{top}.sv"
        source.write_text(body)
        manifest = Path(directory) / "manifest.json"
        manifest.write_text(json.dumps(dict(top=top, clock="clk", launch=["data"], capture=["result"])))
        region = Region.read(manifest, [source], allow_bypass=True)
        graph, method = build(region, mapper="linear", scheduler="relay", score="cells",
                              duplicate=True, report=Path(directory)/"mapping.json")
    if (graph["launch"] != [f"data[{i}]" for i in range(ni)] or
            graph["capture"] != [f"result[{i}]" for i in range(no)]):
        raise ValueError(f"wrong pin order on {top}")
    return graph, method


def model(top, body, widths):
    """Return SystemVerilog and a report with pulse latency and graph identity."""
    graph, method = lower(top, body, widths)
    event = pulses(graph, top.removesuffix("_wave")+"_pulses", NOMINAL, DENSE_PS)
    # Keep the exact physical reference graph. The optional TX pass is
    # scored independently because the dense profile has less hold time.
    plan = schedule(graph, NOMINAL)
    delay = graph["depth"] * NOMINAL.pitch_ps
    return event, dict(
        graph_sha256=digest(graph), rtl_sha256=sha256(body.encode()).hexdigest(),
        event_sha256=sha256(event.encode()).hexdigest(), proof=method,
        depth=graph["depth"], counts=dict(Counter(n["op"] for n in graph["nodes"])),
        launch_pairs=len(graph["inputs"]), outputs=len(graph["capture"]),
        nominal_peak=(delay+NOMINAL.period_ps-1)//NOMINAL.period_ps,
        dense_peak=(delay+DENSE_PS-1)//DENSE_PS, first_output_ps=delay,
        deferred_trial=dict(removed=plan["removed"], net_sites=plan["net_sites"]))
