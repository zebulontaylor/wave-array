"""Map one four-context key solver and compare the same netlist at TT, FF and SS."""

from argparse import ArgumentParser
from collections import defaultdict
import json
import os
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from key.timing import GUARD_PS, TARGET_PS, map_cells, measure, screen

RTL = HERE / "fec_key4.sv"


def sized(folder, tt):
    # The private run renames its top to share exactly the single-context
    # register and clock checks. The two solvers are never read together.
    folder.mkdir(parents=True, exist_ok=True)
    (folder/"abc.constr").write_text("set_driving_cell sky130_fd_sc_hd__buf_2\nset_load 6.0\n")
    script = f'''read_verilog -sv "{RTL}"
hierarchy -top fec_key4
rename fec_key4 fec_key
synth -top fec_key -flatten -noabc
dfflibmap -liberty "{tt}"
abc -dont_use sky130_fd_sc_hd__lpflow_* -liberty "{tt}" -constr abc.constr
clean -purge
delete t:$scopeinfo
rename -hide c:*
rename -enumerate
write_verilog -noattr -noexpr mapped.v
read_liberty -lib -ignore_miss_func "{tt}"
check -assert
tee -o stats.json stat -json -liberty "{tt}"
write_json mapped.json
'''
    (folder/"map.ys").write_text(script)
    screen.run(["yosys", "-Q", "-s", "map.ys"], folder, "yosys.log")


def roots(module):
    """Canonical connectivity with each transparent buffer bypassed."""
    # read_json can renumber bits. Resolve each sink to its named driver.
    sources = {bit:(name,i) for name,port in module["ports"].items()
               if port["direction"] == "input" for i,bit in enumerate(port["bits"])}
    drivers = {}
    nonbuffers = {}
    for name, cell in module["cells"].items():
        kind = cell["type"].removeprefix(screen.PREFIX)
        pins = cell["connections"]
        if kind.startswith(("buf_", "clkbuf_")):
            if set(pins) != {"A", "X"}:
                raise ValueError(f"unexpected buffer ports at {name}")
            drivers[pins["X"][0]] = pins["A"][0]
        else:
            nonbuffers[name] = (kind, pins)
            for pin,bits in pins.items():
                if cell["port_directions"][pin] == "output":
                    for i,bit in enumerate(bits):
                        if bit in sources:
                            raise ValueError(f"multiple drivers for bit {bit}")
                        sources[bit] = (name, pin, i)

    def origin(bit):
        depth = 0
        while bit in drivers:
            bit = drivers[bit]
            depth += 1
            if depth > len(drivers):
                raise ValueError("cycle through buffers")
        return sources[bit] if isinstance(bit,int) else bit

    result = {}
    for name, (kind, pins) in nonbuffers.items():
        if kind == "dfxtp_4":
            kind = "dfxtp_1"
        result[name] = (kind, {pin:tuple(map(origin,bits)) for pin,bits in pins.items()})
    for name, port in module["ports"].items():
        result["port/"+name] = tuple(map(origin, port["bits"]))
    return result


def rebalance(module, fanout=7):
    """Distribute phase and multiplier operands in balanced noninverting trees."""
    cells = module["cells"]
    loads = defaultdict(list)
    for name,cell in cells.items():
        for pin,bits in cell["connections"].items():
            if cell["port_directions"][pin] == "input":
                loads[bits[0]].append((name,pin))
    wire = max(b for v in module["netnames"].values() for b in v["bits"] if isinstance(b,int))

    def leaves(net, removed):
        for name,pin in loads[net]:
            cell = cells[name]
            if cell["type"].removeprefix(screen.PREFIX).startswith(("buf_", "clkbuf_")):
                removed.add(name)
                yield from leaves(cell["connections"]["X"][0], removed)
            else:
                yield name,pin

    sizes = []
    count = 0
    for cell in list(cells.values()):
        if "Q" not in cell["connections"]:
            continue
        source = cell["connections"]["Q"][0]
        removed = set()
        nodes = list(leaves(source, removed))
        if len(nodes) < 100 or any(pin == "DE" for _,pin in nodes):
            continue
        if cell["type"] != screen.PREFIX+"dfxtp_1":
            raise ValueError("unexpected source cell")
        cell["type"] = screen.PREFIX+"dfxtp_4"
        sizes.append(len(nodes))
        for name in removed:
            del cells[name]
        while len(nodes) > fanout:
            parents = []
            for i in range(0, len(nodes), fanout):
                wire += 1
                count += 1
                buf = f"local_buffer_{wire}"
                cells[buf] = {
                    "hide_name": 0, "type": screen.PREFIX+"buf_4",
                    "parameters": {}, "attributes": {},
                    "port_directions": {"A":"input","X":"output"},
                    "connections": {"A":[source],"X":[wire]},
                }
                for sink,pin in nodes[i:i+fanout]:
                    cells[sink]["connections"][pin] = [wire]
                parents.append((buf, "A"))
            nodes = parents
    return dict(drivers=len(sizes), loads=sizes, tree_buffers=count, branch_limit=fanout)


def build(path, tt):
    sized(path/"sized", tt)
    number = map_cells(path/"buffered", tt, "buffered")
    module = json.loads((path/"buffered/mapped.json").read_text())["modules"]["fec_key"]
    reference = json.loads((path/"sized/mapped.json").read_text())["modules"]["fec_key"]
    edits = rebalance(module)
    edits["enable_buffers"] = number
    if roots(reference) != roots(module):
        raise ValueError("changed driver, sink or polarity while rebuilding fanout")
    folder = path/"trees"
    folder.mkdir(exist_ok=True)
    (folder/"trees.json").write_text(json.dumps({"modules":{"fec_key":module}}))
    (folder/"map.ys").write_text(f'''read_json trees.json
clean -purge
write_verilog -noattr -noexpr mapped.v
read_liberty -lib -ignore_miss_func "{tt}"
check -assert
tee -o stats.json stat -json -liberty "{tt}"
write_json mapped.json
''')
    screen.run(["yosys", "-Q", "-s", "map.ys"], folder, "yosys.log")
    final = json.loads((folder/"mapped.json").read_text())["modules"]["fec_key"]
    if roots(reference) != roots(final):
        raise ValueError("changed driver, sink or polarity in final map")
    return edits


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=HERE.parents[3]/"build/fec/key4/map")
    path = parser.parse_args().work.resolve()
    files = [RTL, Path(__file__), HERE.parent/"timing.py", HERE.parent/"measure.tcl"]
    libs = [Path(os.environ["SKY130HD"]).resolve()/(screen.PREFIX+c+".lib") for c in screen.CORNERS]
    results = dict(target_ps=TARGET_PS, guard_ps=GUARD_PS,
                   sources={str(f.relative_to(HERE.parent)):screen.digest(f) for f in files},
                   libraries={lib.name:screen.digest(lib) for lib in libs})
    results["edits"] = build(path, libs[0])
    for variant in ("sized","buffered"):
        results[variant] = measure(path/variant, libs[0])
        print(variant, results[variant], flush=True)
    corners = {}
    for corner,lib in zip(screen.CORNERS, libs):
        group = path/corner
        group.mkdir(exist_ok=True)
        for name in ("stats.json","mapped.v","mapped.json"):
            shutil.copyfile(path/"trees"/name, group/name)
        corners[corner] = measure(group, lib)
        print(corner, corners[corner], flush=True)
    results["corners"] = corners
    results["yosys"] = json.loads((path/"trees/stats.json").read_text())["creator"]
    results["sta"] = (path/"sized/sta.log").read_text().splitlines()[0]
    screen.dump(path/"timing.json", results)


if __name__ == "__main__":
    main()
