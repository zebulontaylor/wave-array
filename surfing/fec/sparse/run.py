#!/usr/bin/env python3
"""Generate independent position masks and a full receiver with the shared divider."""

import argparse
from hashlib import sha256
from itertools import zip_longest
from pathlib import Path
from random import Random
import sys
import json
import subprocess

HERE = Path(__file__).resolve().parent
FEC = HERE.parent
BUILD = HERE.parents[2] / "build/fec/sparse"
sys.path[:0] = [str(FEC), str(FEC / "eval")]
from eval.generate import chien, corrector, transform
from eval.run import cases, key
from reference.rs544 import encode
from rx.run import Frame, frames, trial, IDLE
from syndrome.generate import sources

EXTRA_RTL = 36


def scanner():
    return f"""module fec_sparse_scan #(
    parameter integer PIPELINED = 0,
    parameter integer WAVE_LATENCY = 1
)(
    input wire clk, rst, in_valid,
    input wire [159:0] locator,
    input wire [149:0] evaluator,
    output wire [239:0] values,
    output wire positions_valid
);
    wire [309:0] coefficients = {{evaluator, locator}};
    wire [309:0] first, advanced;
    reg [309:0] state;
    reg [6:0] left;
    localparam integer DELAY = PIPELINED ? 2 : WAVE_LATENCY;
    reg [DELAY:0] valid;
{transform("first", "coefficients", -543)}
{transform("advanced", "state", 8)}
    always @(posedge clk) begin
        state <= in_valid ? first : advanced;
        if (rst) begin
            left <= 0;
            valid <= 0;
        end else begin
            if (in_valid)
                left <= 68;
            else if (left != 0)
                left <= left - 1'b1;
            valid <= {{valid[DELAY-1:0], left != 0}};
        end
    end
    assign positions_valid = valid[DELAY];
    generate
        if (PIPELINED) begin : gen_pipe
            fec_chien_pipe kernel(.clk(clk), .data(state), .result(values));
        end else begin : gen_wave
            fec_chien_wave kernel(.clk(clk), .data(state), .result(values));
        end
    endgenerate
endmodule
"""


def design(pulses):
    extra = int(pulses)
    lane = corrector()
    model = ""
    if pulses:
        from eval.products.active import replacement
        # The pulse renderer imports its own generate.py. Keep its imports
        # isolated from the polynomial fixture generator.
        cmd = [sys.executable, "-B", str(FEC / "eval/products/active.py"), "--render", "--power", "3"]
        model, profile = json.loads(subprocess.check_output(cmd, text=True))
        if (profile["period_ps"], profile["latency"]) != (720, 3):
            raise ValueError("expected a three-edge cube at the 720 ps event clock")
        lane = replacement(lane, 3, 3)
    rtl = (FEC / "rx/fec_rx.sv").read_text()
    if rtl.count("fec_eval #(") != 1:
        raise ValueError("expected one receiver evaluator")
    rtl = rtl.replace("fec_eval #(", f"fec_sparse #(.EXTRA({extra}), ")
    syn = sources()
    package = f"package sparse_config; localparam integer EXTRA = {extra}; endpackage\n"
    return "\n".join([package, syn["fec8x30.sv"], syn["fec_stream.sv"], chien(), lane,
                      scanner(), rtl, model])


def boundary():
    # Two fully occupied adjacent windows on opposite sides of a word
    # boundary. Additional bursts cross each interior 17-beat boundary.
    for start in (529, 0, 529, 0, 121, 136, 257, 272, 393, 408, 129, 265, 401):
        yield [(i, (17*i + 23) % 1023 + 1) for i in range(start, start + 15)]


def evaluator_rows(extra):
    rng = Random(0x17415)
    stimuli, responses, issues = [], {}, set()
    words = [key(changes, rng.randrange(1, 1024)) for changes in boundary()]
    words += list(cases())
    # Any nonzero Omega with a zero locator gives 544 roots and zero derivatives.
    words += [(0, 0x3ff, [(0, 8, 1)] * 68), words[1]]

    def reset():
        for cycle in range(len(stimuli), len(stimuli)+128):
            responses.pop(cycle, None)
            issues.discard(cycle)
        stimuli.append((1, 0, 0, 0))

    def launch(frame, length):
        loc, omega, beats = frame
        start = len(stimuli)
        stimuli.append((0, 1, loc, omega))
        stimuli.extend((0, 0, rng.getrandbits(160), rng.getrandbits(150)) for _ in range(length-1))
        remaining = 15
        for i, (delta, count, failed) in enumerate(beats):
            cycle = start + 18 + EXTRA_RTL + extra + i
            if cycle in responses:
                raise ValueError("overlapping output")
            responses[cycle] = (1 << 85) | (failed << 84) | (count << 80) | delta
        for base in range(0, 68, 17):
            n = min(remaining, sum(b[1] for b in beats[base:base+17]))
            remaining -= n
            issues.update(start + 22 + base + j for j in range(n))

    reset()
    for length in (1, 17, 24, 38, 53, 68, 102):
        launch(words[1], length)
        reset()
    for i, frame in enumerate(words):
        launch(frame, 68 + (rng.randrange(1, 8) if i > 13 and i % 11 == 0 else 0))
    stimuli += [(0, 0, 0, 0)] * 60
    if max(responses) >= len(stimuli):
        raise ValueError("insufficient drain")
    return [(*stimulus, responses.get(i, 0), int(i in issues)) for i, stimulus in enumerate(stimuli)]


def rx_rows(extra):
    words = []
    for j, changes in enumerate(boundary()):
        clean = encode([j+1] + list(range(513)))
        received = clean.copy()
        for index, value in changes:
            received[index] ^= value
        words.append(Frame(received, clean, 15))
    words += list(frames(False))
    stress = words[-10:] + words[:5]
    shift = EXTRA_RTL + extra
    rows = list(trial(words, 224 + shift, stress))
    # The RX harness places three independent faults relative to dense
    # corrections. Move just those strobes to this evaluator's deadline.
    for i in reversed(range(len(rows))):
        stimulus, response = rows[i]
        fault = stimulus & (3 << 80)
        if fault:
            rows[i] = (stimulus ^ fault, response)
            future, answer = rows[i + shift]
            if future & (3 << 80):
                raise ValueError("overlapping fault injections")
            rows[i + shift] = (future | fault, answer)
    return rows, len(words) + len(stress)


def fixture(pulses):
    masks = evaluator_rows(int(pulses))
    rx, frames_ = rx_rows(int(pulses))
    total = max(len(masks), len(rx))
    records, inputs = [], [f"{total} {frames_}"]
    masks.extend([(0, 0, 0, 0, 0, 0)] * (total - len(masks)))
    rx.extend([IDLE] * (total - len(rx)))
    for i, ((rst, valid, loc, omega, delta, issued), (stimulus, response)) in enumerate(zip(masks, rx)):
        inputs.append(f"{rst} {valid} {loc:040x} {omega:038x} {delta:022x} {issued} {stimulus:022x} {response:022x}")
        records.append(f"{i} {delta:022x} {issued} {response:022x}")
    return "\n".join(inputs) + "\n", records, frames_


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    operation = ap.add_mutually_exclusive_group(required=True)
    operation.add_argument("--generate", action="store_true")
    operation.add_argument("--check", type=Path)
    ap.add_argument("--pulses", action="store_true")
    args = ap.parse_args()
    text, records, frames_ = fixture(args.pulses)
    files = {"design.sv": design(args.pulses), "sparse.hex": text}
    if args.generate:
        BUILD.mkdir(parents=True, exist_ok=True)
        for name, body in files.items():
            path = BUILD / name
            if path.is_symlink():
                raise ValueError(f"linked output {path}")
            path.write_text(body)
        return
    for name, body in files.items():
        if (args.check / name).read_bytes() != body.encode():
            raise ValueError(f"stale sparse fixture {name}")
    raw = (args.check / "sparse.log").read_bytes()
    for want, got in zip_longest(records, raw.decode().splitlines()):
        if want != got:
            raise ValueError(f"expected {want!r}, got {got!r}")
    marker = f"PASS fec_sparse_tb frames={frames_}"
    if (args.check / "simulation.log").read_text().splitlines().count(marker) != 1:
        raise ValueError(f"expected one occurrence of {marker}")
    print(f"PASS sparse {len(records)} cycles, {frames_} decoder words, all positions and magnitudes")
    print("sparse.log sha256", sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
