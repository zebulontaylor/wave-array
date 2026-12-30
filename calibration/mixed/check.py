"""Build a four-tap decoder from a measured preset table and check its histories."""

import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


BASE = Path(__file__).resolve().parents[1] / "pvt"


def rows(table):
    if table["feasible"] is not True or not table["entries"]:
        raise ValueError("need a feasible preset table")
    if (table["reference_ps"], table["hold_cycles"]) != (10000, 13):
        raise ValueError("expected a 10 ns reference and 13 clocks per level")
    result = {}
    for entry in table["entries"]:
        code, counts = entry["clk_code"], entry["counts"]
        if (type(code) is not int or not 1 <= code <= 15 or code in result or
                len(counts) != 4 or any(type(k) is not int or not 1 <= k <= 10 for k in counts) or
                counts != sorted(counts) or counts in result.values()):
            raise ValueError(f"invalid or ambiguous code {code} or capture indices {counts}")
        result[code] = counts
    return sorted(result.items())


def sources(table):
    """Return the two synthesizable sources with one constant per approved history."""
    words = [f"20'h{code:x}_" + "".join(f"{k:x}" for k in counts)
             for code, counts in rows(table)]
    packed = ",\n        ".join(", ".join(words[i:i+4]) for i in range(0, len(words), 4))
    decoder, edits = re.subn(r"parameter PRESETS = \{[^}]*\}",
                             "parameter PRESETS = {\n        " + packed + "\n    }",
                             (BASE / "pvt_decode.sv").read_text())
    if edits != 1:
        raise ValueError("expected one PRESETS parameter in pvt_decode.sv")
    return {"pvt_decode.sv": decoder, "wave_clock_pvt.sv": (BASE / "wave_clock_pvt.sv").read_text()}


def oracle(table):
    """Expand each tap's step into a bit in each of ten consecutive readings."""
    cases = []
    for code, counts in rows(table):
        history = [0] * 10
        for bit, first in enumerate(counts):
            for i in range(first - 1, 10):
                history[i] |= 1 << bit
        digits = "".join(f"{value:x}" for value in history)
        cases.append(f"            40'h{digits}: expected = {code};")
    source, edits = re.subn(r"(?:            40'h[0-9a-f]+: expected = [0-9]+;\n)+",
                            "\n".join(cases) + "\n", (BASE / "formal.sv").read_text())
    if edits != 1:
        raise ValueError("expected one history lookup in formal.sv")
    return source


def check(tables, formal=False, write=None):
    """Verify all requested layouts against one decoder before exporting its RTL."""
    paths = [path.resolve() for path in tables]
    table = json.loads(paths[0].read_text())
    rtl = sources(table)
    for path in paths[1:]:
        if sources(json.loads(path.read_text())) != rtl:
            raise ValueError(f"{path} requires a different decoder")
    with tempfile.TemporaryDirectory() as work:
        directory = Path(work) / "rtl"
        directory.mkdir()
        for name, text in rtl.items():
            (directory / name).write_text(text)
        (directory / "formal.sv").write_text(oracle(table))
        for name in ("check.py", "check.ys"):
            shutil.copyfile(BASE / name, directory / name)
        cmd = [sys.executable, "-B", "check.py", *paths]
        if formal:
            cmd.append("--formal")
        subprocess.run(cmd, check=True, cwd=directory)
    if write:
        write.mkdir(parents=True)
        for name, text in rtl.items():
            (write / name).write_text(text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tables", nargs="+", type=Path)
    parser.add_argument("--formal", action="store_true", help="run the four Yosys proofs")
    parser.add_argument("--write", type=Path, help="export both RTL files to a new directory")
    args = parser.parse_args()
    try:
        check(args.tables, args.formal, args.write)
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.returncode)
    except (ValueError, KeyError, OSError, TypeError) as exc:
        parser.error(str(exc))
