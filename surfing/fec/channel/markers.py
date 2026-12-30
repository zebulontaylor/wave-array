"""Check the first 120 bits on each PCS lane against the IEEE Clause 172 table."""

import argparse
from hashlib import sha256
from pathlib import Path
import sys
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from channel.cases import cases, evaluate
from channel.lanes import PCS, PAIRED, SAME_PARITY, serialize, deserialize
from reference import annex
from reference.rs544 import encode

MARKERS = "Clause_172_AlignmentMarkerTables.txt"
DIGEST = "683ad9e3601a90c57260ebb96cfaef044f1f519f0dc033e37e347c7fc6947280"


def table(*, cache=annex.CACHE, fetch=False):
    path = cache / MARKERS
    if path.exists():
        raw = path.read_bytes()
    elif fetch:
        with urlopen(annex.BASE + MARKERS, timeout=30) as response:
            raw = response.read()
    else:
        raise FileNotFoundError(f"{path} missing. Run channel/markers.py --fetch")
    if sha256(raw).hexdigest() != DIGEST:
        raise ValueError(f"unexpected SHA-256 for {MARKERS}")
    if not path.exists():
        cache.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    markers = {}
    for line in raw.decode("ascii").splitlines():
        fields = line.split()
        if fields and fields[0].isdigit():
            markers[int(fields[0])] = bytes(int(v, 16) for v in fields[1:])
    if set(markers) != set(range(32)) or any(len(v) != 15 for v in markers.values()):
        raise ValueError("expected 32 markers of 15 octets")
    return markers


def check_prefix(lanes, markers):
    if len(lanes) != 32:
        raise ValueError("expected 32 PCS lanes")
    for i, lane in enumerate(lanes):
        if (lane & ((1 << 120) - 1)).to_bytes(15, "little") != markers[i]:
            raise ValueError(f"alignment marker differs on lane {i}")


def verify(*, fetch=False):
    words = []
    for name, data, word in annex.examples(fetch=fetch):
        if encode(data) != word:
            raise ValueError(f"encoder differs from {name}")
        words.append(word)
    check_prefix(serialize(words, PCS), table(fetch=fetch))
    for mux in PCS, PAIRED, SAME_PARITY:
        if deserialize(serialize(words, mux), mux) != words:
            raise ValueError("IEEE codewords changed in lane round trip")
    for case in cases():
        if case.name in ("pcs-limit", "paired-over", "same-over", "paired-aligned", "full-drop"):
            evaluate(words, case.masks(words))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", help="cache missing IEEE tables in build/")
    verify(fetch=parser.parse_args().fetch)
    print("PASS 32 Clause 172 alignment markers from Annex 172A, 3 lane maps, 5 decoder cases")
