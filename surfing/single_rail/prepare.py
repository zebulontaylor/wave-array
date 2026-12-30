"""Prepare a settled single-rail tile regression from a mapped physical build."""

import argparse
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT.parent / "wave-physical"))
from surfing.single_rail import map as mapper, tile_vectors, tile_verify


def vectors():
    """Pack the four physical bursts, walking bits and a seeded stream."""
    words = [word for burst in tile_vectors.stimuli().values() for word, _ in burst]
    for bit in range(64):
        words.extend((1 << bit, ((1 << 64) - 1) ^ (1 << bit)))
    rng = random.Random(tile_verify.SEED)
    words.extend(rng.getrandbits(64) for _ in range(10_000))
    return "".join(f"{word:016x}{tile_vectors.tile(word):010x}\n" for word in words)


def prepare(variant, out):
    _, mapped = tile_verify.load(variant)
    out.mkdir(parents=True, exist_ok=True)
    (out / "mapped.v").write_bytes(mapped)
    (out / "vectors.hex").write_text(vectors())
    tile_verify.write_models(out)
    # Keep the original instances for VCS and import only the gate functions.
    mapper.yosys(out, "gates", """read_liberty small.lib
write_verilog -noattr gates.v
read_verilog mapped.v collapsed.v
hierarchy -check -top tile
check -assert
""")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("variant", type=Path, help="tile directory with design.json and mapped.v")
    args = parser.parse_args()
    prepare(args.variant, ROOT / "build/surfing/single_rail")
