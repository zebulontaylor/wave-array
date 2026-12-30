"""Exercise both syndrome calls and the Chien map at the same projected period."""

import argparse
from hashlib import sha256
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rx.run import BUILD, HERE, IDLE, RESET, ROOT, T, check, frames, schedule


def fixture():
    cases = list(frames(True))
    # Clean, single error, 15 errors, parity burst, two uncorrectables,
    # nearest-neighbor miscorrection and three independent injected faults.
    words = [cases[0], cases[2], cases[T+1], *cases[-7:]]
    rows = [RESET, *schedule(words, 224), *([IDLE] * 4)]
    inputs = [str(len(rows))]
    records = []
    for cycle, (stimulus, result) in enumerate(rows):
        inputs.append(f"{stimulus:022x} {stimulus:022x} {result:022x} {result:022x}")
        records.append(f"{cycle} {result:022x} {result:022x}")

    # Preserve the same handshake and checker. The sample still precedes
    # each active edge by 1 ps with the projected 380 ps high interval.
    bench = (HERE/"fec_rx_tb.sv").read_text()
    for source, value in (("#359;", "#569;"), ("#360 clk = 0;", "#380 clk = 0;")):
        if bench.count(source) != 1:
            raise ValueError("unexpected RX clock generator")
        bench = bench.replace(source, value)
    config = "package fec_rx_config;\n    localparam integer LATENCY = 2;\nendpackage\n"
    return {"projected_tb.sv": bench, "config.sv": config,
            "rx.hex": "\n".join(inputs)+"\n"}, records, len(words)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--generate", action="store_true")
    mode.add_argument("--check", type=Path)
    args = parser.parse_args()
    for script in ("syndrome/generate.py", "eval/generate.py", "pulses/projected.py"):
        command = [sys.executable, "-B", str(HERE.parent/script)]
        subprocess.run(command + (["--check"] if args.check else []), cwd=ROOT, check=True)
    files, records, count = fixture()
    if args.generate:
        BUILD.mkdir(parents=True, exist_ok=True)
        for name, body in files.items():
            path = BUILD/name
            if path.is_symlink():
                raise ValueError(f"linked decoder input {name}")
            path.write_text(body)
    else:
        for name, body in files.items():
            if (args.check/name).read_bytes() != body.encode():
                raise ValueError(f"changed decoder input {name}")
        check(records, args.check/"rx.log")
        marker = f"PASS fec_rx_tb frames={count}"
        if (args.check/"simulation.log").read_text().splitlines().count(marker) != 1:
            raise ValueError(f"missing or duplicate {marker}")
        print("rx.log sha256", sha256((args.check/"rx.log").read_bytes()).hexdigest())
    print(f"RX projected 950 ps, {len(records)} clocks per decoder, "
          f"{count} consecutive codewords")


if __name__ == "__main__":
    main()
