"""Verify Ethernet RS(544,514) against the IEEE 802.3df Annex 172A tables."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import re
from urllib.request import urlopen

if __package__:
    from .rs544 import K, M, N, NSYM, encode, syndromes
else:
    from rs544 import K, M, N, NSYM, encode, syndromes


CACHE = Path(__file__).resolve().parents[3] / "build/fec/reference"
BASE = "https://ieee802.org/3/publication/df/"
INPUTS = "Annex_172A_Table_172A-1_and_Table_172A-2.txt"
WORDS = "Annex_172A_Table_172A-3_to_Table_172A-6.txt"
HASHES = {
    INPUTS: "ee44d9397b60f9ded36e7f2984a88a71a80f88ea6c999b7a854d45084fe463e7",
    WORDS: "50df65c0b52a9ce1aa398766507efd244b6b184c91d4b00ff617254cb253b7a0",
}


def _tables(name, count, rows, width, cache, fetch):
    path = cache / name
    if path.exists():
        raw = path.read_bytes()
    elif fetch:
        with urlopen(BASE + name, timeout=30) as response:
            raw = response.read()
    else:
        raise FileNotFoundError(f"{path} missing. Run python3 -B surfing/fec/reference/annex.py --fetch")
    if sha256(raw).hexdigest() != HASHES[name]:
        raise ValueError(f"unexpected SHA-256 for {name}")
    if not path.exists():
        cache.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)

    sections = re.split(r"\n{2,}", raw.decode("ascii").replace("\r\n", "\n").strip())
    if len(sections) != 2 * count:
        raise ValueError(f"expected {count} tables in {name}")
    tables = []
    for block in sections[1::2]:
        lines = block.splitlines()
        if len(lines) != rows or any(len(row) != (width + 3) // 4 or int(row, 16) >= 1 << width
                                     for row in lines):
            raise ValueError(f"expected {rows} rows of {width} bits in {name}")
        tables.append("".join(f"{int(row, 16):0{width}b}" for row in lines))
    return tables


def examples(*, cache=CACHE, fetch=False):
    """Yield (name, 514 input symbols, 544 published output symbols) for both flows."""
    inputs = _tables(INPUTS, 2, 40, 257, cache, fetch)
    outputs = _tables(WORDS, 4, 17, 320, cache, fetch)
    for flow, bits in enumerate(inputs):
        # Input rows are bit streams. Keep 257 bits per row, then split
        # into 10-bit groups across row boundaries, first bit at weight 1.
        stream = [int(bits[j:j+M][::-1], 2) for j in range(0, 2*K*M, M)]
        for index, lane in enumerate("AB"):
            # Output tables print the numeric symbols, high bit first.
            digits = outputs[2*flow + index]
            word = [int(digits[j:j+M], 2) for j in range(0, N*M, M)]
            yield f"ieee172a_{flow}{lane}", stream[index::2], word


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", help="download missing IEEE tables into build/")
    args = parser.parse_args()
    for name, data, word in examples(fetch=args.fetch):
        if encode(data) != word or syndromes(word) != [0] * NSYM:
            raise SystemExit(f"{name} differs from the published codeword")
        print(f"PASS {name} {K} message symbols, {NSYM} parity symbols, {NSYM} zero syndromes")
