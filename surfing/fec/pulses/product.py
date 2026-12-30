"""Prove a nonlinear product graph, then expose its registered pulse interface."""

import json
from pathlib import Path
import tempfile

from eval.products.generate import source
from pulses.adapter import NOMINAL
from pulses.trained import fixture, timed
from surfing.lower import Region
from surfing.lower.pipeline import digest
from surfing.lower.prove import validate, prove

ROOT = Path(__file__).resolve().parents[4]


def register_product(top, *, period_ps, latency, nominal=False):
    """Return the requested event model and its timing origin. Never change profiles implicitly."""
    if top not in ("fec_pow3_wave", "fec_pow15_wave"):
        raise ValueError("expected the cubing or fifteenth-power kernel")
    if nominal:
        if (period_ps, latency) != (NOMINAL.period_ps, 3):
            raise ValueError("nominal trial uses 720 ps and three-edge capture")
        path = ROOT/"wave-physical/surfing/fec"/top/"graph.json"
        graph = json.loads(path.read_bytes())
        high_ps = period_ps//2
        # A common transmitter phase leaves the returning pulse in the third slot.
        windows = [[420+i*NOMINAL.pitch_ps, 420+i*NOMINAL.pitch_ps+NOMINAL.width_ps]
                   for i in range(graph["depth"]+1)]
        timing = dict(period_ps=period_ps, latency=latency, graph_sha256=digest(graph),
                      input_ps=200, tx_ps=windows[0], receiver_ps=windows[-1][0]+100,
                      levels=[dict(assist_ps=a, pulse_ps=b) for a, b in zip(windows, windows[1:])],
                      source="Ideal 112 ps inertial delay, functional witness only.")
    else:
        graph, cal, _ = fixture(top)
        timing = cal["timing"]
        high_ps = cal["settings"]["high_ps"]
        if (period_ps, latency) != (timing["period_ps"], timing["latency"]):
            raise ValueError("requested period or latency differs from frozen profile")

    with tempfile.TemporaryDirectory() as work:
        body = Path(work)/"product.sv"
        body.write_text(source(top.removeprefix("fec_").removesuffix("_wave")))
        manifest = Path(work)/"manifest.json"
        manifest.write_text(json.dumps(dict(top=top, clock="clk", launch=["data"], capture=["result"])))
        region = Region.read(manifest, [body])
        validate(graph, region)
        prove(graph, region.manifest, region.module, region.sources)

    model = timed(region, graph, timing) + f"""
module {top}(input wire clk, input wire [9:0] data, output wire [9:0] result);
    wire launch = !$isunknown(data);
    wire valid;
    wire [9:0] decoded;
    {top}_exec dut(.clk, .reset(1'b0), .launch, .data, .valid, .result(decoded));
    assign result = valid ? decoded : 'x;
endmodule
"""
    return model, dict(top=top, graph_sha256=digest(graph), cells=len(graph["nodes"]),
                       depth=graph["depth"], timing=timing, nominal=nominal,
                       source=timing["source"], period_ps=period_ps, latency=latency, high_ps=high_ps)
