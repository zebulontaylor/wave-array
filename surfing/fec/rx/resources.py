"""Count generic Yosys bit cells and memory bits, preserving module boundaries."""

import argparse
from collections import Counter
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[3]
FEC = Path("surfing/fec")
BUILD = Path("build/fec")
RX = (BUILD/"syndrome/fec8x30.sv", BUILD/"syndrome/fec_stream.sv",
      BUILD/"eval/fec_chien.sv", BUILD/"eval/fec_eval.sv",
      FEC/"key/fec_key.sv", FEC/"rx/fec_rx.sv")
LINK = (*RX, Path("elastic/wave_boundary.sv"), BUILD/"encoder/fec_tx_maps.sv",
        FEC/"encoder/fec_encode_stream.sv", FEC/"gearbox/fec_bank.sv", FEC/"gearbox/fec_link.sv")
SOURCES = {
    "fec_rx": RX,
    "fec_rx_key4": (*RX[:4], BUILD/"eval/fec_eval_local.sv", FEC/"key/interleaved/fec_key4.sv",
                    FEC/"rx/fec_mask_dispatch.sv", BUILD/"rx_key4/fec_rx_key4.sv"),
    "fec_link": LINK,
    "fec_link_striped": (*LINK, BUILD/"striped/fec_stripe_maps.sv", FEC/"gearbox/fec_striped.sv"),
}
MODES = {"fec_rx": ("wave", "wave2", "pipe"), "fec_rx_key4": ("full", "compact", "retimed"),
         "fec_link": ("wave", "pipe"),
         "fec_link_striped": ("wave",)}

# Each slot stores a word, a correction mask, 30 syndromes and eight
# status bits. The seven arrays are shared by all slots in one decoder.
SLOT_BITS = 2*5440 + 300 + 8
GEAR_BITS = 2*4*17*1280
TX_BITS = GEAR_BITS + 16*4*140  # Yosys pads each TX history to four entries.
ARRAYS = {"fec_rx": (7, 5*SLOT_BITS),
          "fec_link": (168, TX_BITS + GEAR_BITS + 16*5*SLOT_BITS),
          "fec_link_striped": (64, TX_BITS + 4*9*SLOT_BITS)}


def memory_layout(top, mode):
    if top != "fec_rx_key4":
        return ARRAYS[top]
    if mode == "full":
        return 7, 7*SLOT_BITS
    slots = 8 if mode == "retimed" else 7
    return 8, slots*(5440 + 308 + 310) + 3*5440


def inputs(top):
    """Rebuild the generated RTL in memory to avoid an older build directory."""
    sys.path.insert(0, str(ROOT/FEC))
    from encoder.generate import maps
    from eval.generate import chien, corrector
    from gearbox.striped import maps as stripes
    from syndrome.generate import sources

    generated = {BUILD/"syndrome"/name: body for name, body in sources().items()}
    generated.update({BUILD/"eval/fec_chien.sv": chien(), BUILD/"eval/fec_eval.sv": corrector(),
                      BUILD/"encoder/fec_tx_maps.sv": maps(), BUILD/"striped/fec_stripe_maps.sv": stripes()})
    if top == "fec_rx_key4":
        from rx.key4 import variant
        generated[BUILD/"rx_key4/fec_rx_key4.sv"] = variant()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"fec_eval_local.sv"
            script = ROOT.parent/"wave-physical/pareto/fec_eval/audit.py"
            subprocess.run([sys.executable, "-B", str(script), "--emit", str(path)], check=True)
            generated[BUILD/"eval/fec_eval_local.sv"] = path.read_text()
    return {path: generated[path].encode() if path in generated else (ROOT/path).read_bytes()
            for path in SOURCES[top]}


def count(modules, top):
    """Expand each instance count without flattening repeated arithmetic blocks."""
    @lru_cache(maxsize=None)
    def visit(name):
        cells = Counter()
        for cell in modules[name]["cells"].values():
            kind = cell["type"]
            if kind in modules:
                cells.update(visit(kind))
            elif kind == "$mem_v2":
                params = cell["parameters"]
                cells["memory_bits"] += int(params["WIDTH"], 2)*int(params["SIZE"], 2)
                cells["memory_arrays"] += 1
            elif kind.startswith("$_"):
                cells["flops" if "DFF" in kind else "logic_cells"] += 1
                cells[kind] += 1
            else:
                raise ValueError(f"unmapped cell {kind} in {name}")
        return cells
    return visit(top)


def recipe(top, mode):
    src = SOURCES[top]
    commands = ["read_verilog -sv " + " ".join(map(str, src))]
    if top == "fec_rx_key4":
        slots = 8 if mode == "retimed" else 7
        commands.append(f"chparam -set SLOTS {slots} -set COMPACT {int(mode != 'full')} "
                        f"-set PIPELINED {int(mode == 'retimed')} {top}")
    elif top != "fec_link_striped":
        commands.append(f"chparam -set PIPELINED {int(mode == 'pipe')} {top}")
    if mode == "wave2":
        commands.append("chparam -set SYNDROME_LATENCY 2 -set EVAL_LATENCY 2 fec_rx")
    # Stop before memory_map. Keep each memory with its read/write ports
    # instead of charging it as a bank of standard-cell flops and muxes.
    commands.extend((f"synth -top {top} -run begin:fine", "opt -fast -full",
                     "techmap", "opt -fast", "check -assert"))
    return commands


def screen(top, mode, output, files, hashes):
    commands = recipe(top, mode)
    with tempfile.TemporaryDirectory() as work:
        for name, content in files.items():
            source = Path(work)/name
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_bytes(content)
        path = Path(work)/"netlist.json"
        command = "; ".join([*commands, f'write_json "{path}"'])
        with (output/f"{top}_{mode}.log").open("w") as log:
            subprocess.run(["yosys", "-Q", "-p", command], stdout=log, check=True, cwd=work)
        netlist = json.loads(path.read_text())
    cells = count(netlist["modules"], top)
    print(f"{top} {mode}  {cells['flops']} flops, {cells['memory_bits']} memory bits "
          f"in {cells['memory_arrays']} arrays, {cells['logic_cells']} logic cells", flush=True)
    return dict(yosys=netlist["creator"], commands=commands, sources=hashes, cells=dict(cells))


def validate(top, hashes, report):
    if set(report) != set(MODES[top]):
        raise ValueError(f"missing or unexpected variants in {top}")
    for mode, row in report.items():
        if hashes != row["sources"] or row["commands"] != recipe(top, mode):
            raise ValueError(f"{top} {mode} synthesis inputs changed")
        cells = row["cells"]
        for name, flop in (("flops", True), ("logic_cells", False)):
            total = sum(n for k, n in cells.items() if k.startswith("$_") and ("DFF" in k) == flop)
            if cells[name] != total or total <= 0:
                raise ValueError(f"{top} {mode} inconsistent {name}")
        if (cells["memory_arrays"], cells["memory_bits"]) != memory_layout(top, mode):
            raise ValueError(f"{top} {mode} inconsistent memory layout")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--top", choices=SOURCES, default="fec_rx")
    parser.add_argument("--out", type=Path, default=ROOT/BUILD/"rx/resources")
    parser.add_argument("--check", action="store_true",
                        help="check saved inputs and totals without running Yosys")
    args = parser.parse_args()
    files = inputs(args.top)
    hashes = {str(path): sha256(content).hexdigest() for path, content in files.items()}
    if args.check:
        saved = ROOT/FEC/"rx/resources"/f"{args.top}.json"
        validate(args.top, hashes, json.loads(saved.read_text()))
        print(f"Checked {saved}")
        return
    args.out.mkdir(parents=True, exist_ok=True)
    report = {mode: screen(args.top, mode, args.out, files, hashes) for mode in MODES[args.top]}
    validate(args.top, hashes, report)
    (args.out/f"{args.top}.json").write_text(json.dumps(report, indent=2, sort_keys=True)+"\n")


if __name__ == "__main__":
    main()
