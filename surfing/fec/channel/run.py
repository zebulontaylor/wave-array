"""Generate and check the contiguous channel burst regression for fec_link_tb."""

import argparse
from hashlib import sha256
from pathlib import Path
import subprocess
import sys

FEC = Path(__file__).resolve().parents[1]
ROOT = FEC.parents[1]
sys.path.insert(0, str(FEC))
from channel.cases import groups
from gearbox.vectors import ROWS, RX_FIRST, TX_FIRST, compare


def fixture(frames):
    """All rows are valid between reset and drain. The channel is sampled before the edge."""
    start_tx = ROWS - 1 + TX_FIRST
    start_rx = ROWS - 1 + RX_FIRST
    end = len(frames) * ROWS
    clocks, trace = [], []
    for i in range(-1, end + start_rx + 1):
        data = mask = 0
        valid = 0 <= i < end
        if valid:
            data = frames[i//ROWS].data[i%ROWS]
        channel = i - start_tx - 1
        if 0 <= channel < end:
            n, row = divmod(channel, ROWS)
            mask = frames[n].error[row]
            trace.append(f"C {i+1} {frames[n].tx[row] ^ mask:0320x}")
        if 0 <= i - start_tx < end:
            n, row = divmod(i - start_tx, ROWS)
            trace.append(f"T {i+1} {int(row == ROWS-1)} {frames[n].tx[row]:0320x}")
        if 0 <= i - start_rx < end:
            n, row = divmod(i - start_rx, ROWS)
            group = frames[n]
            trace.append(f"R {i+1} {int(row == ROWS-1)} {group.corrected:04x} "
                         f"{group.failed:x} {group.rx[row]:0320x}")
        clocks.append(f"{int(i < 0)} {int(valid)} {data:0320x} {mask:0320x}\n")
    return f"{len(clocks)}\n" + "".join(clocks), trace


def check(path, stimulus, trace, count):
    if (path/"link.hex").read_bytes() != stimulus.encode():
        raise ValueError("channel stimulus differs from the generated fixture")
    log = (path/"link.log").read_bytes()
    compare(trace, log.decode().splitlines())
    marker = f"PASS fec_link_tb frames={count}"
    if (path/"simulation.log").read_text().splitlines().count(marker) != 1:
        raise ValueError(f"missing or duplicate {marker}")
    return sha256(log).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--generate", action="store_true")
    mode.add_argument("--check", type=Path)
    args = parser.parse_args()
    for part in ("syndrome", "encoder", "eval"):
        cmd = [sys.executable, "-B", str(FEC / part / "generate.py")]
        subprocess.run(cmd + (["--check"] if args.check else []), cwd=ROOT, check=True)
    frames = [group for _, group, _ in groups()]
    stimulus, trace = fixture(frames)
    if args.generate:
        out = ROOT / "build/fec/link/link.hex"
        out.parent.mkdir(parents=True, exist_ok=True)
        if out.is_symlink():
            raise ValueError(f"linked output {out}")
        out.write_text(stimulus)
    else:
        digest = check(args.check, stimulus, trace, len(frames))
        print(f"PASS {len(frames)} groups, {4*len(frames)} codewords, "
              f"{len(frames)*ROWS} consecutive link beats")
        print("link.log sha256", digest)


if __name__ == "__main__":
    main()
