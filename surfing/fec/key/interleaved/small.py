"""Trade timing margin for area on the same four-context datapath."""

from argparse import ArgumentParser
import json
import os
from pathlib import Path
import re
import shutil

if __package__:
    from .timing import HERE, measure, roots, screen
else:
    from timing import HERE, measure, roots, screen


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=HERE.parents[3]/"build/fec/key4/map")
    path = parser.parse_args().work.resolve()
    base = path/"buffered"
    manifest = json.loads((path/"timing.json").read_text())
    for name,digest in manifest["sources"].items():
        if digest != screen.digest(HERE.parent/name):
            raise ValueError(f"source changed, rerun timing.py before small.py for {name}")
    if screen.digest(base/"mapped.v") != manifest["buffered"]["mapped_sha256"]:
        raise ValueError("changed enable-buffered netlist")

    # Keep every enable tree. Resize only the clock buffer used as a
    # data repeater on the limiting multiplier path.
    pins = re.findall(r"(\w+)/X \(sky130_fd_sc_hd__clkbuf_1\)", (base/"D_max.rpt").read_text())
    if len(pins) != 1:
        raise ValueError("expected a single clkbuf_1 in the worst data path")
    module = json.loads((base/"mapped.json").read_text())["modules"]["fec_key"]
    cell = module["cells"][pins[0]]
    if cell["type"] != screen.PREFIX+"clkbuf_1":
        raise ValueError("unexpected gate type on the critical path")
    cell["type"] = screen.PREFIX+"buf_2"
    folder = path/"small"
    folder.mkdir(exist_ok=True)
    (folder/"trees.json").write_text(json.dumps({"modules":{"fec_key":module}}))
    shutil.copyfile(base/"map.ys", folder/"map.ys")
    screen.run(["yosys", "-Q", "-s", "map.ys"], folder, "yosys.log")
    reference = json.loads((path/"sized/mapped.json").read_text())["modules"]["fec_key"]
    candidate = json.loads((folder/"mapped.json").read_text())["modules"]["fec_key"]
    if roots(reference) != roots(candidate):
        raise ValueError("changed driver, sink or polarity in the small map")

    corners = {}
    for corner in screen.CORNERS:
        group = folder/corner
        group.mkdir(exist_ok=True)
        for name in ("stats.json","mapped.v","mapped.json"):
            shutil.copyfile(folder/name, group/name)
        lib = Path(os.environ["SKY130HD"]).resolve()/(screen.PREFIX+corner+".lib")
        if screen.digest(lib) != manifest["libraries"][lib.name]:
            raise ValueError(f"changed Liberty file {lib}")
        corners[corner] = measure(group, lib)
        print(corner, corners[corner], flush=True)
    results = dict(parent_sha256=screen.digest(path/"timing.json"),
                   source_sha256=screen.digest(Path(__file__)), changed_cell=pins[0],
                   old_type="clkbuf_1", new_type="buf_2", corners=corners)
    screen.dump(path/"small.json", results)


if __name__ == "__main__":
    main()
