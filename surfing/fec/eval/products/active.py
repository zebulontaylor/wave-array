#!/usr/bin/env python3
"""Run a timed power cone directly in all eight lanes of a complete decoder."""

from argparse import ArgumentParser
from hashlib import sha256
from itertools import zip_longest
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
FEC = HERE.parents[1]
BUILD = HERE.parents[3] / "build/fec"
WORK = BUILD / "products_path"


def render(power, trained):
    # The pulse renderer and local RTL generator both have a generate.py.
    # Keep their import paths separate in two interpreters.
    sys.path = [str(FEC)] + [p for p in sys.path if Path(p).resolve() != HERE]
    from pulses.product import register_product
    from pulses.trained import fixture

    top = f"fec_pow{power}_wave"
    if trained:
        _, profile, _ = fixture(top)
        period = profile["timing"]["period_ps"]
        latency = profile["timing"]["latency"]
    else:
        period, latency = 720, 3
    rtl, report = register_product(top, period_ps=period, latency=latency, nominal=not trained)
    print(json.dumps([rtl, report]))


def replacement(body, exponent, latency):
    """Replace the original first multiplier, or the first two, with no alternate return."""
    original = {3: 2, 15: 5}[exponent]
    extra = max(0, latency-original)
    pad = max(0, original-latency)
    name = f"d{exponent}"
    circuit = [
        "    wire [9:0] powered, effective;",
        f"    fec_pow{exponent}_wave cone(.clk(clk), .data(odd), .result(powered));",
    ]
    previous = "powered"
    for i in range(pad):
        circuit += [f"    reg [9:0] aligned{i};",
                    f"    always @(posedge clk) aligned{i} <= {previous};"]
        previous = f"aligned{i}"
    circuit += [f"    assign effective = {previous};", f"    assign {name} = effective;"]
    start = body.index("    fec_eval_mul #(.POWER(2))  m0")
    stop = body.index("    fec_eval_mul #", start+1)
    if exponent == 15:
        stop = body.index("    fec_eval_mul #", stop+1)
    body = body[:start] + "\n".join(circuit) + "\n" + body[stop:]
    # Restrict changes to the lane's delay registers. Other modules have similar
    # field names, including reduced[8] and advanced[8].
    prefix, lane = body.split("module fec_eval_lane", 1)
    lane, suffix = lane.split("module fec_eval #", 1)
    for text, shifted in (
        ("[0:8]", f"[0:{8+extra}]"), ("[0:11]", f"[0:{11+extra}]"),
        ("i<9;", f"i<{9+extra};"), ("i<12;", f"i<{12+extra};"),
        (".rhs(d[8])", f".rhs(d[{8+extra}])"),
        (".rhs(numerator[11])", f".rhs(numerator[{11+extra}])"),
        ("[14:0] roots", f"[{14+extra}:0] roots"), ("[13:0],", f"[{13+extra}:0],"),
        ("roots[14]", f"roots[{14+extra}]"), ("invalid[14]", f"invalid[{14+extra}]"),
    ):
        if lane.count(text) != (2 if text == "[13:0]," else 1):
            raise ValueError(f"unmatched correction pipeline field {text}")
        lane = lane.replace(text, shifted)
    if suffix.count("DELAY = 17 +") != 1:
        raise ValueError("missing validity alignment")
    suffix = suffix.replace("DELAY = 17 +", f"DELAY = {17+extra} +")
    return prefix + "module fec_eval_lane" + lane + "module fec_eval #" + suffix


def stimulus(exponent, profile):
    from run import vectors, power, mul

    image, records = vectors()
    events = {(tag, int(edge)): int(v,16) for tag,edge,v in (row.split() for row in records)}
    inputs = [int(v, 16) for v in image.splitlines()[1:]]
    inputs += inputs[:68]
    extra = max(0, profile["latency"] - {3:2, 15:5}[exponent])
    effective = {3:137, 15:140}[exponent] + extra
    fault = 136 + effective
    correct = power(events["D",134], exponent)
    upset = correct ^ 1
    cycles = 430 + extra
    header = [cycles, profile["period_ps"], profile["high_ps"], extra, effective,
              fault, correct, upset]
    image = " ".join(map(str, header))+"\n"+"".join(f"{v:020x}\n" for v in inputs)
    results = {}
    for i, data in enumerate(inputs):
        j = i % 136
        odd, num = events["D",134+j], events["N",134+j]
        delta = events["FIX",150+j]
        root = events["HIT",149+j]
        error = i == 136
        cone = power(odd, exponent)
        effective_value = cone ^ int(error)
        propagated = power(effective_value, 85 if exponent == 3 else 17)
        changed = mul(num, power(mul(odd, power(propagated, 2)), 2))
        if (changed != events["MAG",149+j]) != error:
            raise ValueError("fault must change only the selected correction")
        bad = i >= 136
        returned = data if bad else data ^ delta
        status = (int(bad) << 5) | ((0 if bad else 15) << 1) | int(i%68 == 67)
        for tag, start, word in (
            ("D", 134, odd),
            ("P", effective, effective_value),
            ("F", 150+extra, (root << 80) | (changed if root else 0)),
            ("R", 222+extra, (status << 80) | returned),
        ):
            results.setdefault(start+i, {})[tag] = word
    lines = [f"{tag} {i} {word:022x}" for i, row in sorted(results.items())
             for tag, word in sorted(row.items())]
    return image, lines


def artifacts(exponent, trained, check):
    from eval.generate import chien, corrector
    from syndrome.generate import sources

    cmd = [sys.executable, "-B", str(Path(__file__)), "--render", "--power", str(exponent)]
    if trained:
        cmd.append("--trained")
    model, profile = json.loads(subprocess.check_output(cmd, text=True))
    image, lines = stimulus(exponent, profile)
    rtl = replacement(corrector(), exponent, profile["latency"])
    with TemporaryDirectory() as directory:
        test = Path(directory) / "path.sv"
        test.write_text(rtl + chien() + f"""
(* blackbox *) module fec_pow{exponent}_wave(input clk, input [9:0] data, output [9:0] result);
endmodule
""")
        subprocess.run(["yosys", "-q", "-p", f'read_verilog -sv "{test}"; '
                        'hierarchy -top fec_eval -check; proc; check -assert'], check=True)
    profile["model_sha256"] = sha256(model.encode()).hexdigest()
    profile["eval_sha256"] = sha256(rtl.encode()).hexdigest()
    files = {WORK / "fec_eval.sv": rtl, WORK / "fec_pow3.sv": model,
             WORK / "products.hex": image, WORK / "profile.json": json.dumps(profile, indent=2)+"\n",
             BUILD / "eval/fec_chien.sv": chien()}
    for key, content in sources().items():
        if key in ("fec_stream.sv", "fec8x30.sv"):
            files[BUILD / "syndrome" / key] = content
    for path, content in files.items():
        if check:
            if path.read_text() != content:
                raise ValueError(f"stale input {path}")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
    return profile, lines


def main():
    ap = ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--generate", action="store_true")
    mode.add_argument("--check", type=Path)
    mode.add_argument("--render", action="store_true")
    ap.add_argument("--trained", action="store_true")
    ap.add_argument("--power", type=int, choices=(3, 15), default=3)
    args = ap.parse_args()
    if args.render:
        render(args.power, args.trained)
        return
    sys.path.insert(0, str(FEC))
    profile, expected = artifacts(args.power, args.trained, args.check is not None)
    print(profile["top"], profile["period_ps"], "ps, latency", profile["latency"], profile["source"])
    if args.check:
        path = args.check / "products_rx.log"
        for i,(row, ref) in enumerate(zip_longest(path.read_text().splitlines(), expected), 1):
            if row != ref:
                raise ValueError(f"{path.name} line {i}, expected {ref}, got {row}")
        print(f"Verified {len(expected)} observations, two corrected words, one rejected power fault")
        print("products_rx.log sha256", sha256(path.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
