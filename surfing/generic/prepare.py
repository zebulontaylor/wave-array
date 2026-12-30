"""Prepare settled RTL and single-rail comparisons for the CAE launcher."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import random
import subprocess
import sys

SURFING = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SURFING))
from kernels import reference

LAUNCHES = 10_000
SEED = 0x57A9E


def words(width):
    """Exercise both directions of each input bit before the seeded stream."""
    mask = (1 << width) - 1
    alternating = sum(1 << bit for bit in range(0, width, 2))
    directed = [0, mask, 0, mask, alternating, mask ^ alternating]
    for bit in range(width):
        directed.extend((1 << bit, mask ^ (1 << bit)))
    if len(directed) > LAUNCHES:
        raise ValueError("too many directed inputs for the launch count")
    rng = random.Random(SEED)
    return directed + [rng.getrandbits(width) for _ in range(LAUNCHES - len(directed))]


def vectors(top, inputs, outputs):
    """Pack input ports above the expected result, low port first in each group."""
    width = sum(inputs.values())
    result_width = sum(outputs.values())
    digits = (width + result_width + 3) // 4
    for word in words(width):
        values = {}
        remaining = word
        for name, bits in inputs.items():
            values[name] = remaining & ((1 << bits) - 1)
            remaining >>= bits
        expected = reference.evaluate(top, values)
        if expected.keys() != outputs.keys():
            raise ValueError(f"wrong reference ports for {top}")
        row = word
        for name, bits in reversed(outputs.items()):
            value = expected[name]
            if not 0 <= value < 1 << bits:
                raise ValueError(f"reference exceeds {top}.{name} width")
            row = (row << bits) | value
        yield f"{row:0{digits}x}\n"


def connections(ports, signal):
    offset = 0
    pins = []
    for name, bits in ports.items():
        pins.append(f".{name}({signal}[{offset} +: {bits}])")
        offset += bits
    return ", ".join(pins)


def bench(top, inputs, outputs, mapped):
    width = sum(inputs.values())
    result = sum(outputs.values())
    pins = connections(inputs, "word")
    mode = "mapped" if mapped else "rtl"
    dut = "    assign observed = rtl;"
    if mapped:
        dut = f"    settled netlist ({pins}, {connections(outputs, 'observed')});"
    return f"""`timescale 1ns/1ps
module generic_tb;
    localparam int LAUNCHES = {LAUNCHES};
    logic [{width + result - 1}:0] vectors [0:LAUNCHES-1];
    logic [{width - 1}:0] word;
    wire [{result - 1}:0] rtl, observed;
    string path;

    {top} original ({pins}, {connections(outputs, 'rtl')});
{dut}

    initial begin
        if (!$value$plusargs("vectors=%s", path))
            $fatal(1, "Missing vector file");
        $readmemh(path, vectors);
        for (int launch = 0; launch < LAUNCHES; launch++) begin
            word = vectors[launch][{width + result - 1}:{result}];
            #1;
            if ($isunknown(vectors[launch]) || rtl !== vectors[launch][{result - 1}:0]
                || observed !== vectors[launch][{result - 1}:0])
                $fatal(1, "{top} launch=%0d word=%h rtl=%h observed=%h expected=%h",
                       launch, word, rtl, observed, vectors[launch][{result - 1}:0]);
        end
        $display("PASS generic_tb top={top} mode={mode} launches=%0d", LAUNCHES);
        $finish;
    end
endmodule
"""


def stage_mapped(out, candidate, top, rtl, ports):
    """Use the exact mapped gate functions and relay wrapper from the proof."""
    proof_data = (candidate / "proof.json").read_bytes()
    proof = json.loads(proof_data)
    if proof["top"] != top or list(proof["rtl_sha256"].values()) != [sha256(rtl).hexdigest()]:
        raise ValueError(f"{candidate} was proved against different RTL")
    for name in ("interface.json", "design.json", "mapped.v", "collapsed.v", "small.lib"):
        data = (candidate / name).read_bytes()
        if proof["sha256"][name] != sha256(data).hexdigest():
            raise ValueError(f"{candidate}/{name} differs from the proof")
        (out / name).write_bytes(data)
    (out / "proof.json").write_bytes(proof_data)
    interface = json.loads((out / "interface.json").read_text())
    for direction in ("input", "output"):
        widths = {p["name"]: p["width"] for p in interface["ports"] if p["direction"] == direction}
        if widths != ports[direction + "s"]:
            raise ValueError(f"{candidate} has different {direction} ports")
    script = """read_liberty small.lib
write_verilog -noattr gates.v
read_verilog mapped.v collapsed.v
hierarchy -check -top settled
check -assert
"""
    (out / "gates.ys").write_text(script)
    subprocess.run(["yosys", "-ql", "gates.log", "gates.ys"], cwd=out, check=True)


def prepare(out, candidates):
    selected = {}
    for candidate in candidates:
        top = json.loads((candidate / "interface.json").read_text())["top"]
        if top not in reference.MANIFEST or top in selected:
            raise ValueError(f"unknown or repeated benchmark {top}")
        selected[top] = candidate
    plan = {}
    for top in selected or reference.MANIFEST:
        ports = reference.MANIFEST[top]
        folder = out / top
        folder.mkdir()
        rtl = (SURFING / "kernels" / f"{top}.sv").read_bytes()
        (folder / "rtl.sv").write_bytes(rtl)
        if selected:
            stage_mapped(folder, selected[top], top, rtl, ports)
        (folder / "vectors.hex").write_text("".join(vectors(top, **ports)))
        (folder / "generic_tb.sv").write_text(bench(top, **ports, mapped=bool(selected)))
        plan[top] = "mapped" if selected else "rtl"
    (out / "plan.json").write_text(json.dumps(plan, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path, help="empty run directory")
    parser.add_argument("candidate", nargs="*", type=Path, help="one proved candidate per benchmark")
    args = parser.parse_args()
    try:
        prepare(args.out, args.candidate)
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))
