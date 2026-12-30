"""Prepare the settled arithmetic regression for a routed single-rail dot."""

import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT.parent / "wave-physical"))
from surfing.compile_dot.fast_dot import stimuli
from surfing.single_rail import check, evidence, map as mapper, route, sizes, stress
from surfing.wires.report import digest


def vectors():
    """Pack b, a and the full 10-bit sum into each 42-bit vector."""
    bursts = stimuli()
    words = [word for role in ("carry", "fresh", "train", "holdout") for word, _ in bursts[role]]
    words.extend(stress.DIRECTED)
    for bit in range(32):
        words.extend((1 << bit, 0xffffffff ^ (1 << bit)))
    words.extend(stress.random_words(10_000, seed=15))
    return "".join(f"{(word << 10) | check.dot4(word):011x}\n" for word in words)


def prepare(variant, out, liberty):
    summary, _ = evidence.inventory(variant)
    design = json.loads((variant / "design.json").read_text())
    if (design["inputs"] != mapper.INPUTS or design["outputs"] != mapper.OUTPUTS
            or not design.get("evaluates") or design["sha256"][mapper.RTL.name] != digest(mapper.RTL)):
        raise ValueError("expected a single-rail dot mapped from the current dot4.sv")
    if digest(liberty) != summary["platform_sha256"][mapper.TT]:
        raise ValueError("TT library differs from the routed dot")
    out.mkdir(parents=True, exist_ok=True)
    (out / "mapped.v").write_bytes((variant / "mapped.v").read_bytes())
    (out / "collapsed.v").write_text(mapper.collapsed(design))
    (out / "vectors.hex").write_text(vectors())
    # Include rewritten majority gates and drive variants outside the synthesis set.
    sizes.write_library(out, liberty)
    mapper.yosys(out, "gates", """read_liberty small.lib
write_verilog -noattr gates.v
read_verilog mapped.v collapsed.v
hierarchy -check -top dot
check -assert
""")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("variant", type=Path, help="routed single-rail dot directory")
    args = parser.parse_args()
    liberty = Path(os.getenv("SKY130HD", route.OPENROAD / "test/sky130hd")) / mapper.TT
    prepare(args.variant, ROOT / "build/surfing/single_rail_dot", liberty)
