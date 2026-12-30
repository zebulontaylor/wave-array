"""Reconstruct the trained VCS transmitter times and compare all captures to field arithmetic."""

from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from reference.rs544 import alpha, mul
from trained import fixture, generate


def expected(top, word):
    if top in ("fec4_wave", "fec8_wave"):
        value = 0
        for _ in range(4 if top == "fec4_wave" else 8):
            value = mul(value, alpha(17)) ^ (word & 1023)
            word >>= 10
        return value
    exponent = {"fec_pow3_wave": 3, "fec_pow15_wave": 15}[top]
    value = 1
    for _ in range(exponent):
        value = mul(value, word)
    return value


def replay(top, row):
    graph, fit, words = fixture(top)
    if row["exit_code"] != 0 or row["top"] != "fec_trained_tb":
        raise ValueError("failed or unrelated simulation")
    files = generate(top)
    for name, content in files.items():
        if sha256(content.encode()).hexdigest() != row["inputs"]["build/fec/trained/"+name]:
            raise ValueError(f"stale {name}")
    t = fit["timing"]
    period, k = t["period_ps"], t["latency"]
    # The bench opens inputs after 3 ns. The first positive clock edge
    # follows by the absolute data phase. Each capture is checked 1 ps later.
    first = 3000 - fit["settings"]["data_offset_ps"]
    center = sum(t["tx_ps"])//2
    digits = (len(graph["launch"])+3)//4
    markers = []
    for i, (word, answer) in enumerate(words):
        if expected(top, word) != answer:
            raise ValueError("wrong holdout reference")
        launch = first + i*period
        pulse = launch + center
        data = f"{word:0{digits}x}"
        markers.append((pulse, f"SURF_CONE name={top} issue={i+1} tx_ps={pulse} word={data}"))
        markers.append((launch+k*period+1, f"FEC_TRAINED word={data} got={answer:03x}"))
    ordered = [s for _, s in sorted(markers)]
    ordered.append(f"PASS fec_trained_tb top={top} words={len(words)}")
    if row["markers"] != ordered:
        raise ValueError(f"{top} changed launch timing, value, count or capture order")
    return len(words)


if __name__ == "__main__":
    evidence = json.loads((HERE.parent/"bench/evidence.json").read_bytes())
    prefix = "wave-fec-trained "
    entries = {k[len(prefix):]: v for k, v in evidence["runs"].items() if k.startswith(prefix)}
    if "fec4_wave" not in entries:
        raise SystemExit("missing FEC4 training record")
    count = sum(replay(top, row) for top, row in entries.items())
    print(f"PASS {count} timed launches and ordered captures across {', '.join(entries)}")
