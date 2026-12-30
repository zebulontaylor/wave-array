"""Build the four-context RX variant and check its reserved-slot schedule."""

import argparse
from collections import deque
from hashlib import sha256
from itertools import zip_longest
from pathlib import Path
from random import Random
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rx.run import HERE, ROOT, BEATS, IDLE, RESET, frames, pack

BUILD = ROOT/"build/fec/rx_key4"
# Slots, delayed mask allocation, retimed registered evaluation.
MODES = ((7, False, False), (7, True, False), (8, True, True))


def variant():
    """Keep the tested checker and storage path common with the 60-edge solver."""
    source = (HERE/"fec_rx.sv").read_text()

    def replace(old, new, count=1):
        nonlocal source
        if source.count(old) != count:
            raise ValueError(f"unexpected RX source for {old!r}")
        source = source.replace(old, new)

    replace("module fec_rx #(", """module fec_rx_key4 #(
    parameter integer SLOTS = 7,
    parameter integer COMPACT = 1,""")
    replace("    output wire last\n);", """    output wire last,
    output reg fault
);
    if (SLOTS != 7 && SLOTS != 8)
        initial $fatal(1, "use seven or eight RX slots");
    localparam integer WORDS = 68*SLOTS;
    localparam integer MASK_WORDS = COMPACT ? 204 : WORDS;
    localparam integer ADDR = $clog2(WORDS);""")
    replace("    fec_key key_solver (", """    wire key_ready, dispatch_fault, launch;
    wire [309:0] coefficients;
    wire [309:0] key = key_failed ? 310'd1 : {evaluator, locator};
    fec_key4 key_solver (
        .in_tag(8'b0), .out_tag(), .in_ready(key_ready),""")
    replace("    fec_eval #", """    generate
        if (COMPACT) begin : queued
            fec_mask_dispatch #(.SLOTS(SLOTS)) dispatch(
                .clk(clk), .rst(rst), .key_valid(key_valid), .key(key),
                .retire(out_valid && out_ready && last),
                .launch(launch), .coefficients(coefficients), .fault(dispatch_fault));
        end else begin : direct
            assign launch = key_valid;
            assign coefficients = key;
            assign dispatch_fault = 0;
        end
    endgenerate
    always @(posedge clk)
        fault <= !rst && (fault || dispatch_fault || (syndrome_valid && !key_ready));

    fec_eval #""")
    replace(""".in_valid(key_valid),
        .locator(key_failed ? 160'd1 : locator),
        .evaluator(key_failed ? 150'd0 : evaluator),""",
            """.in_valid(launch),
        .locator(coefficients[159:0]), .evaluator(coefficients[309:160]),""")
    start = source.index("    fec_eval #")
    stop = source.index(";", start)+1
    original = source[start:stop]
    retimed = original.replace("fec_eval #", "fec_eval_local #").replace(
        ".in_valid(launch),", ".in_valid(launch), .key_failed(1'b0),")
    replace(original, f"""    generate
        if (PIPELINED) begin : local_eval
{retimed}
        end else begin : original_eval
{original}
        end
    endgenerate""")
    replace("slot == 4", "slot == SLOTS-1")
    replace("[0:4]", "[0:SLOTS-1]", 5)
    replace("fec_rx_queue queue (", "fec_rx_key4_queue #(.SLOTS(SLOTS)) queue (")
    replace("received [0:339]", "received [0:WORDS-1]")
    replace("masks [0:339]", "masks [0:MASK_WORDS-1]")
    replace("[8:0] write_addr, mask_addr, read_addr;", "[ADDR-1:0] write_addr, mask_addr, mask_read, read_addr;")
    replace("[8:0] advance(input [8:0] addr)", "[ADDR-1:0] advance(input [ADDR-1:0] addr)")
    replace("addr == 339", "addr == WORDS-1")
    replace("mask_addr <= 0;", "mask_addr <= 0;\n            mask_read <= 0;")
    replace("mask_addr <= advance(mask_addr);",
            "mask_addr <= mask_addr == MASK_WORDS-1 ? 0 : mask_addr + 1'b1;")
    replace("mask_q <= masks[read_addr];", """mask_q <= masks[COMPACT ? mask_read : read_addr];
                mask_read <= mask_read == MASK_WORDS-1 ? 0 : mask_read + 1'b1;""")
    replace("module fec_rx_queue(", "module fec_rx_key4_queue #(parameter integer SLOTS = 7)(")
    replace("reg [2:0] reserved, available;", "reg [3:0] reserved, available;")
    replace("reserved < 5", "reserved < SLOTS", 2)
    replace("reserved <= 5", "reserved <= SLOTS")
    replace("reg [2:0] pending;", "reg [3:0] pending;")
    return source


def stream(words, mode, stop=None, stress=False):
    """Count accepted input words and ordered retirements independently of key timing."""
    slots, compact, pipe = mode
    # Pipeline and queued-key latency apply to the complete word. An
    # earlier blocked word can push the actual first transfer farther out.
    first_output = 401 + int(compact) + 4*int(pipe)
    rng = Random(0x5447)
    offers = [pack(w.received) for w in words]
    results = [pack(w.decoded) for w in words]
    pending = deque()
    sent = read = index = tick = held = blocked = reuse = 0
    while index < len(words) or pending:
        if tick == stop:
            return
        consume = stop is None and (not stress or (tick > 1050 and rng.randrange(6) != 0))
        response = 0
        if pending and pending[0][0] <= tick:
            _, j = pending[0]
            word = words[j]
            last = read == BEATS-1
            response = (1 << 86) | (word.failed << 85) | (word.corrected << 81) | (last << 80)
            response |= results[j][read]
            if consume:
                if last:
                    reuse += len(pending) == slots
                    pending.popleft()
                read = (read+1) % BEATS
        ready = len(pending) < slots
        valid = index < len(words) and (held or not stress or rng.randrange(11) != 0)
        data = offers[index][sent] if valid else 0
        yield (valid << 83) | (consume << 82) | data, (ready << 87) | response
        held = valid and not ready
        blocked += held
        if valid and ready:
            sent = (sent+1) % BEATS
            if not sent:
                pending.append((tick + first_output - BEATS + 2, index))
                index += 1
        tick += 1
        if tick > 8000:
            raise ValueError("word queue did not drain")
    if stress:
        if not blocked or not reuse:
            raise ValueError("expected full queue and same-cycle reuse")
    elif blocked or tick != len(words)*BEATS + first_output + 1:
        raise ValueError("missed continuous transfers")


def fixture():
    words = [word for word in frames(True) if not word.fault]
    stress = words[-14:] + words[:10]

    def trial(mode):
        yield RESET
        for stop in (67, 250, 390, 1024):
            yield from stream(words, mode, stop=stop)
            yield RESET
        yield from stream(words, mode)
        yield from stream(stress, mode, stress=True)
        for _ in range(500):
            yield IDLE

    inputs, trace = [], []
    for tick, group in enumerate(zip_longest(*(trial(m) for m in MODES), fillvalue=IDLE)):
        signals = " ".join(f"{s:022x}" for s, _ in group)
        response = " ".join(f"{r:022x}" for _, r in group)
        inputs.append(signals + " " + response)
        trace.append(f"{tick} {response}")
    image = str(len(inputs))+"\n"+"\n".join(inputs)+"\n"
    return {"fec_rx_key4.sv": variant(), "key4_rx.hex": image}, trace, len(words)+len(stress)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--generate", action="store_true")
    mode.add_argument("--check", type=Path)
    args = parser.parse_args()
    for script in ("syndrome/generate.py", "eval/generate.py"):
        cmd = [sys.executable, "-B", str(HERE.parent/script)]
        subprocess.run(cmd + (["--check"] if args.check else []), cwd=ROOT, check=True)
    with tempfile.TemporaryDirectory() as temp:
        model = BUILD.parent/"eval/fec_eval_local.sv"
        path = Path(temp)/model.name if args.check else model
        script = ROOT.parent/"wave-physical/pareto/fec_eval/audit.py"
        subprocess.run([sys.executable, "-B", str(script), "--emit", str(path)], check=True)
        if args.check and path.read_bytes() != (args.check/path.name).read_bytes():
            raise ValueError("changed retimed evaluator")
    files, trace, count = fixture()
    if args.generate:
        BUILD.mkdir(parents=True, exist_ok=True)
        for name, source in files.items():
            path = BUILD/name
            if path.is_symlink():
                raise ValueError(f"linked decoder input {name}")
            path.write_text(source)
        return
    for name, body in files.items():
        if (args.check/name).read_bytes() != body.encode():
            raise ValueError(f"changed solver fixture {name}")
    log = (args.check/"key4_rx.log").read_bytes()
    for i, (want, got) in enumerate(zip_longest(trace, log.decode().splitlines())):
        if want != got:
            raise ValueError(f"edge {i} expected {want!r}, got {got!r}")
    marker = f"PASS fec_rx_key4_tb frames={count}"
    if (args.check/"simulation.log").read_text().splitlines().count(marker) != 1:
        raise ValueError(f"missing or duplicate {marker}")
    print(f"Verified {len(trace)} cycles per stream, {count} words per decoder")
    print("key4_rx.log sha256", sha256(log).hexdigest())


if __name__ == "__main__":
    main()
