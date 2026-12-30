"""Render a measured training profile and run the disjoint physical test words."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[4]
EDA = ROOT/"wave-eda"
RENDERER = ROOT/"wave-rv32/surfing"
sys.path[:0] = [str(EDA), str(RENDERER/"cones"), str(RENDERER/"exec")]
from model import checked, timed
from surfing.lower.pipeline import digest
from surfing.lower.prove import validate

TRIALS = {"fec4_wave": "estimated4", "fec8_wave": "coupled8",
          "fec_pow3_wave": "estimatedPow3", "fec_pow15_wave": "estimatedPow15"}


def vectors(path, ni, no):
    lines = path.read_text().splitlines()
    result = [tuple(int(x, 16) for x in line.split()) for line in lines]
    if not result or any(not (0 <= x < 1 << ni and 0 <= y < 1 << no) for x, y in result):
        raise ValueError(f"wrong operand width in {path.name}")
    return result


def fixture(top):
    base = ROOT/"wave-physical/surfing/fec"/top
    fit = EDA/"surfing/transfer/fec"/TRIALS[top]
    g = json.loads((base/"graph.json").read_bytes())
    validate(g)
    cal = json.loads((fit/"fit.json").read_bytes())
    frozen = json.loads((fit/"forecast.json").read_bytes())
    settings, timing = cal["settings"], cal["timing"]
    if (cal["verdict"] != "pass" or digest(g) != settings["graph_sha256"]
            or digest(cal) != frozen["forecast"]["calibration_sha256"]
            or timing["period_ps"] != settings["period_ps"]
            or timing["latency"] != settings["cycles"]):
        raise ValueError("training trial and event profile disagree")
    checked(g, timing)
    ni, no = len(g["launch"]), len(g["capture"])
    if (g["name"] != top or g["launch"] != [f"data[{i}]" for i in range(ni)]
            or g["capture"] != [f"result[{i}]" for i in range(no)]):
        raise ValueError("expected packed data and result")
    train = vectors(base/"train.hex", ni, no)
    holdout = vectors(base/"holdout.hex", ni, no)
    drain = max(3, settings["cycles"], (g["depth"]+3)//4)
    inputs = [x for x, _ in train]
    if (digest(inputs+[inputs[-1]]*drain) != cal["calibration_words_sha256"]
            or digest(holdout) != frozen["holdout_sha256"]
            or set(inputs).intersection(x for x, _ in holdout) or len(holdout) != 8):
        raise ValueError("unexpected training or holdout words")
    return g, cal, holdout


def render(g, cal, holdout):
    ni, no = len(g["launch"]), len(g["capture"])
    top = g["name"]
    s, timing = cal["settings"], cal["timing"]
    # The physical graph has already fixed all packed bit names and order.
    region = SimpleNamespace(
        launch=g["launch"], capture=g["capture"],
        manifest=dict(top=top, launch=["data"], capture=["result"]),
        module={"ports": {"data": {"bits": range(ni)}, "result": {"bits": range(no)}}})
    rtl = timed(region, g, timing)
    period, high, phase = s["period_ps"], s["high_ps"], s["data_offset_ps"]
    if not (high > 1 and high-period < phase < 0):
        raise ValueError("external data phase must fall strictly inside the low clock interval")
    lines = [rtl, "", "module fec_trained_tb;",
             f"    localparam integer N = {len(holdout)}, K = {s['cycles']};",
             "    bit clk, launch;",
             f"    logic [{ni-1}:0] data, words [0:N-1];",
             f"    logic [{no-1}:0] expected [0:N-1];",
             f"    wire [{no-1}:0] result;",
             "    wire valid;",
             f"    {top}_exec dut(.clk, .launch, .reset(1'b0), .valid, .data, .result);",
             "    initial begin"]
    for i, (word, value) in enumerate(holdout):
        lines += [f"        words[{i}] = {ni}'h{word:x};",
                  f"        expected[{i}] = {no}'h{value:x};"]
    lines += [
        "        #3000;",
        "        for (int j = 0; j < N + K + 1; j++) begin",
        "            launch = j < N;",
        "            data = launch ? words[j] : '0;",
        f"            #{-phase} clk = 1;",
        "            #1;",
        "            if (j >= K && j < N + K) begin",
        "                if (valid !== 1 || result !== expected[j-K])",
        '                    $fatal(1, "unexpected capture %0d", j-K);',
        '                $display("FEC_TRAINED word=%h got=%h", words[j-K], result);',
        "            end else if (j == N + K && valid !== 0)",
        '                $fatal(1, "extra capture");',
        f"            #{high-1} clk = 0;",
        f"            #{period-high+phase};",
        "        end",
        f'        $display("PASS fec_trained_tb top={top} words={len(holdout)}");',
        "        $finish;",
        "    end",
        "endmodule",
        ""]
    return "\n".join(lines)


def generate(top):
    g, cal, holdout = fixture(top)
    sv = render(g, cal, holdout)
    row = dict(top=top, samples_sha256=cal["samples_sha256"], deck_sha256=cal["deck_sha256"],
               timing=cal["timing"], phase_ps=cal["settings"]["data_offset_ps"],
               high_ps=cal["settings"]["high_ps"], fit_sha256=digest(cal),
               holdout_sha256=digest(holdout), rtl_sha256=sha256(sv.encode()).hexdigest())
    return {"trained.sv": sv, "trained.json": json.dumps(row, indent=2, sort_keys=True)+"\n"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=TRIALS, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        files = generate(args.case)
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
        print(f"PASS measured event profile {args.case}")
    except (OSError, KeyError, ValueError) as error:
        parser.error(str(error))
