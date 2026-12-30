"""Generate and verify the registered 80-bit TX, error channel and RX lane."""

import argparse
from hashlib import sha256
from itertools import zip_longest
from pathlib import Path
from random import Random
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from decoder import decode, overload
from reference.rs544 import K, N, T, encode
from rx.key4 import variant
from rx.run import BEATS, HERE, ROOT, pack

BUILD = ROOT/"build/fec/rx_lane"


def source():
    # Keep both syndrome recurrences and all slot logic aligned with the
    # tested decoder. Register the queued coefficients before evaluation.
    body = variant()
    if body.count("fec_stream #") != 2:
        raise ValueError("expected two syndrome passes")
    body = body.replace("fec_stream #", "fec_stream2 #")
    start = body.index("    generate\n        if (PIPELINED) begin : local_eval")
    end = body.index("    endgenerate", start) + len("    endgenerate")
    body = body[:start] + """    reg [309:0] key_q;
    reg evaluate_q;
    always @(posedge clk) begin
        key_q <= coefficients;
        evaluate_q <= !rst && launch;
    end
    fec_eval_local #(.PIPELINED(1)) evaluate (
        .clk(clk), .rst(rst), .in_valid(evaluate_q), .key_failed(1'b0),
        .locator(key_q[159:0]), .evaluator(key_q[309:160]),
        .out_valid(delta_valid), .delta(delta), .root_count(root_count),
        .failed(eval_failed));""" + body[end:]
    return body + """
// XOR applies to the encoded beat on each valid TX transfer.
module fec_lane(
    input wire clk, rst, in_valid,
    input wire [79:0] data, error_mask,
    output wire tx_valid,
    output wire [79:0] tx_data,
    output wire out_valid,
    output wire [79:0] result,
    output wire failed, last,
    output wire [3:0] corrected,
    output reg fault
);
    wire ready, rx_fault;
    reg channel_valid;
    reg [79:0] channel;
    fec_encode_group4 #(.PIPELINED(1)) tx (
        .clk(clk), .rst(rst), .in_valid(in_valid), .data(data),
        .out_valid(tx_valid), .result(tx_data));
    always @(posedge clk) begin
        channel_valid <= !rst && tx_valid;
        channel <= tx_data ^ error_mask;
        fault <= !rst && (fault || rx_fault || (channel_valid && !ready));
    end
    fec_rx_key4 #(.SLOTS(8), .COMPACT(1), .PIPELINED(1)) rx (
        .clk(clk), .rst(rst), .in_valid(channel_valid), .data(channel),
        .in_ready(ready), .out_ready(1'b1), .out_valid(out_valid),
        .result(result), .corrected(corrected), .failed(failed), .last(last),
        .fault(rx_fault));
endmodule
"""


def components(check=False):
    for name, folder in (("encoder/group4/generate.py", "encoder/group4"),
                         ("fold/generate.py", "fold"), ("syndrome/balanced.py", "balanced")):
        cmd = [sys.executable, "-B", str(HERE.parent/name)]
        if folder != "encoder/group4":
            cmd.extend(("--out", str(BUILD.parent/folder)))
        subprocess.run(cmd + (["--check"] if check else []), cwd=ROOT, check=True)
    with tempfile.TemporaryDirectory() as temp:
        model = BUILD.parent/"eval/fec_eval_local.sv"
        path = Path(temp)/model.name if check else model
        script = ROOT.parent/"wave-physical/pareto/fec_eval/audit.py"
        subprocess.run([sys.executable, "-B", str(script), "--emit", str(path)], check=True)
        if check and path.read_bytes() != model.read_bytes():
            raise ValueError("changed retimed evaluator")


def fixture():
    """Predict the clock and value of each stage from the last accepted input beat."""
    from reference.rs544 import syndromes

    rng = Random(0x544408)
    cycles, trace = [], []
    frames = 0

    def word(tag):
        data = [0x355, tag] + [rng.getrandbits(10) for _ in range(K-2)]
        clean = encode(data)
        received = clean.copy()
        kind = tag % 20
        if kind == 19:
            received = list(overload(clean))
        else:
            if kind <= T:
                positions = rng.sample(range(N), kind)
            elif kind == 16:
                positions = range(K-7, K+8)
            elif kind == 17:
                positions = range(N-T, N)
            else:
                positions = (0, N-1)
            for pos in positions:
                received[pos] ^= rng.randrange(1, 1024)
        answer = decode(received)
        if answer.failed != (kind == 19) or answer.word != tuple(received if answer.failed else clean):
            raise ValueError(f"bad channel case {tag}")
        return clean, received, answer

    def epoch(count, cutoff=None):
        nonlocal frames
        cycles.append((1, 1, rng.getrandbits(80), rng.getrandbits(80)))
        start = len(cycles)
        drive, masks, events = [], {}, {}

        def log(tick, label, fields=""):
            row = events.setdefault(tick, {})
            if label in row:
                raise ValueError(f"double {label} at {tick}")
            row[label] = f"{label} {start+tick}{fields}"

        for tag in range(count):
            clean, received, answer = word(tag)
            source = pack(clean[:K] + [x ^ 1023 for x in clean[K:]])
            for index, (data, tx, rx) in enumerate(zip(source, pack(clean), pack(received))):
                if tag >= 148 and (index in (0, 64, 67) or rng.randrange(8) == 0):
                    drive.extend((0, rng.getrandbits(80)) for _ in range(rng.randrange(1, 4)))
                tick = len(drive)
                drive.append((1, data))
                masks[tick+5] = tx ^ rx
                log(tick+4, "T", f" {tx:020x}")
                log(tick+5, "C", f" {rx:020x}")

            tail = len(drive)-1
            syndrome = sum(x << (10*j) for j, x in enumerate(syndromes(received)))
            log(tail+12, "S", f" {syndrome:075x}")
            log(tail+253, "K", f" {answer.degree:02x} {int(answer.failed)}")
            log(tail+255, "A")
            delta = [x ^ y for x, y in zip(received, answer.word)]
            for offset, (mask, result) in enumerate(zip(pack(delta), pack(answer.word))):
                log(tail+276+offset, "D", f" {mask:020x}")
                status = f" {int(answer.failed)} {answer.corrected:x} {int(offset==BEATS-1)}"
                log(tail+352+offset, "R", f"{status} {result:020x}")
            log(tail+350, "V", f" {0 if answer.failed else syndrome:075x}")
        duration = cutoff if cutoff is not None else max(events)+6
        for tick in range(duration):
            valid, data = drive[tick] if tick < len(drive) else (0, 0)
            cycles.append((0, valid, data, masks.get(tick, 0)))
            for label in "TCSKADVR":
                if label in events.get(tick, {}):
                    row = events[tick][label]
                    trace.append(row)
                    if label == "R" and row.split()[4] == "1":
                        frames += 1

    # Cancel work during TX assembly, solving, correction and partial readout.
    for cutoff in (65, 250, 375, 456):
        epoch(7, cutoff)
    epoch(156)
    image = str(len(cycles))+"\n"+"".join(f"{r} {v} {d:020x} {m:020x}\n" for r,v,d,m in cycles)
    return {"lane.hex": image, "fec_lane.sv": source()}, trace, frames


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--generate", action="store_true")
    mode.add_argument("--check", type=Path)
    args = parser.parse_args()
    components(args.check)
    files, trace, count = fixture()
    if args.generate:
        BUILD.mkdir(parents=True, exist_ok=True)
        for name, body in files.items():
            path = BUILD/name
            if path.is_symlink():
                raise ValueError(f"linked lane input {name}")
            path.write_text(body)
        return
    for name, body in files.items():
        if (args.check/name).read_bytes() != body.encode():
            raise ValueError(f"changed lane fixture {name}")
    log = (args.check/"lane.log").read_bytes()
    for i, (want, got) in enumerate(zip_longest(trace, log.decode().splitlines()), 1):
        if want != got:
            raise ValueError(f"lane.log line {i} expected {want!r}, got {got!r}")
    marker = f"PASS fec_lane_tb frames={count}"
    if (args.check/"simulation.log").read_text().splitlines().count(marker) != 1:
        raise ValueError(f"missing or duplicate {marker}")
    print(f"Verified {count} codewords and {len(trace)} internal and external events")
    print("lane.log sha256", sha256(log).hexdigest())


if __name__ == "__main__":
    main()
