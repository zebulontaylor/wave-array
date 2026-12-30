"""Screen the key recurrence with ideal-clock SKY130 HD TT, before placement."""

from argparse import ArgumentParser
from collections import defaultdict
import csv
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3] / "wave-physical/scripts"))
import screen

GUARD_PS = 20
TARGET_PS = 1505.88
RTL = HERE / "fec_key.sv"
SCRIPTS = (RTL, HERE / "measure.tcl", Path(__file__))


def enable_trees(original, output):
    """Split large enable nets into noninverting trees of fanout at most eight."""
    module = json.loads(original.read_text())["modules"]["fec_key"]
    cells = module["cells"]
    enable = defaultdict(list)
    for name, cell in cells.items():
        if "DE" in cell["connections"]:
            enable[cell["connections"]["DE"][0]].append(name)
    wire = max(bit for net in module["netnames"].values()
               for bit in net["bits"] if isinstance(bit, int))
    roots, original_pins = {}, {}
    for source, names in enable.items():
        if len(names) <= 24:
            continue
        # Preserve every original driver. Insert only buf_4 cells between
        # the old net and its clock-enable loads, from leaves to root.
        nodes = [(name, "DE") for name in names]
        original_pins.update({name: source for name in names})
        while len(nodes) > 8:
            parents = []
            for i in range(0, len(nodes), 8):
                wire += 1
                buf = f"key_buffer_{wire}"
                cells[buf] = {
                    "hide_name": 0, "type": screen.PREFIX+"buf_4",
                    "parameters": {}, "attributes": {},
                    "port_directions": {"A": "input", "X": "output"},
                    "connections": {"A": [source], "X": [wire]},
                }
                roots[wire] = buf
                for instance, port in nodes[i:i+8]:
                    cells[instance]["connections"][port] = [wire]
                parents.append((buf, "A"))
            nodes = parents

    for name, wanted in original_pins.items():
        pin = cells[name]["connections"]["DE"][0]
        depth = 0
        while pin in roots:
            depth += 1
            if depth > len(roots):
                raise ValueError("cycle in enable tree")
            pin = cells[roots[pin]]["connections"]["A"][0]
        if pin != wanted or not depth:
            raise ValueError("changed enable source")
    output.write_text(json.dumps({"modules": {"fec_key": module}}))
    return len(roots)


def map_cells(path, tt, variant):
    path.mkdir(parents=True, exist_ok=True)
    count = 0
    if variant == "buffered":
        count = enable_trees(path.parent / "sized/mapped.json", path / "trees.json")
        script = "read_json trees.json\n"
    else:
        constraint = ""
        if variant == "sized":
            (path / "abc.constr").write_text("set_driving_cell sky130_fd_sc_hd__buf_2\nset_load 6.0\n")
            constraint = " -constr abc.constr"
        script = f'''read_verilog -sv "{RTL}"
synth -top fec_key -flatten -noabc
dfflibmap -liberty "{tt}"
abc -dont_use sky130_fd_sc_hd__lpflow_* -liberty "{tt}"{constraint}
clean -purge
delete t:$scopeinfo
rename -hide c:*
rename -enumerate
'''
    script += f'''write_verilog -noattr -noexpr mapped.v
read_liberty -lib -ignore_miss_func "{tt}"
check -assert
tee -o stats.json stat -json -liberty "{tt}"
write_json mapped.json
'''
    (path / "map.ys").write_text(script)
    screen.run(["yosys", "-Q", "-s", "map.ys"], path, "yosys.log")
    return count


def measure(path, tt):
    screen.run(["sta", "-no_init", "-exit", str(HERE / "measure.tcl")], path, "sta.log",
               LIB=str(tt))
    if "Warning:" in (path / "sta.log").read_text():
        raise ValueError(f"OpenSTA warning in {path}")
    module = json.loads((path / "mapped.json").read_text())["modules"]["fec_key"]
    stats, = json.loads((path / "stats.json").read_text())["modules"].values()
    regs = {name:cell["connections"] for name,cell in module["cells"].items()
            if "CLK" in cell["connections"] and "Q" in cell["connections"]}
    names = {bit: f"{name}[{i}]" if len(net["bits"]) > 1 else name
             for name,net in module["netnames"].items() for i,bit in enumerate(net["bits"])}

    def register(pin):
        return names[regs[pin.split("/")[0]]["Q"][0]]

    paths = {}
    with (path / "endpoints.tsv").open() as data:
        for row in csv.DictReader(data, delimiter="\t"):
            pin = row["pin"]
            if sum(pin in reg for reg in regs.values()) != int(row["count"]):
                raise ValueError(f"incomplete {pin} endpoint set")
            arrival = float(row["arrival_ps"]) - float(row["capture_ps"])
            margin = float(row["margin_ps"])
            if row["sense"] == "max":
                field, timing = "setup_ps", arrival + margin + GUARD_PS
                slack = 10000 - arrival - margin
            else:
                field, timing = "hold_slack_ps", arrival - margin - GUARD_PS
                slack = arrival - margin
            if abs(slack - float(row["slack_ps"])) > 0.02:
                raise ValueError(f"inconsistent path report for {pin}")
            paths[pin+"_"+row["sense"]] = dict(start=register(row["launch"]),
                                               end=register(row["capture"]), **{field:round(timing, 3)})
    if set(paths) != {"D_max", "D_min", "DE_min", "DE_max"}:
        raise ValueError("missing data or enable path")
    pulse = screen.check_pulses(path / "pulse.rpt", {n+"/CLK" for n in regs}, GUARD_PS)
    violations = {}
    for name in ("max_slew", "max_capacitance", "max_fanout"):
        lines = (path / (name+".rpt")).read_text().strip()
        count = lines.count("(VIOLATED)")
        if lines and not count:
            raise ValueError(f"unrecognized {name} report")
        violations[name] = count
    return dict(area_um2=stats["area"], flops=len(regs), paths=paths,
                pulse_min_ps=pulse["min_period_ps"], violations=violations,
                mapped_sha256=screen.digest(path / "mapped.v"))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=HERE.parents[2] / "build/fec/key/tt")
    args = parser.parse_args()
    tt = Path(os.environ["SKY130HD"]).resolve() / (screen.PREFIX+screen.CORNERS[0]+".lib")
    results = dict(target_ps=TARGET_PS, guard_ps=GUARD_PS, liberty=tt.name,
                   liberty_sha256=screen.digest(tt),
                   sources={path.name:screen.digest(path) for path in SCRIPTS})
    for variant in ("base", "sized", "buffered"):
        folder = args.work.resolve() / variant
        buffers = map_cells(folder, tt, variant)
        results[variant] = dict(added_buffers=buffers, **measure(folder, tt))
        if variant == "base":
            report = json.loads((folder / "stats.json").read_text())
            results["yosys"] = report["creator"]
            results["sta"] = (folder / "sta.log").read_text().splitlines()[0]
        print(variant, results[variant], flush=True)
    screen.dump(args.work / "timing.json", results)


if __name__ == "__main__":
    main()
