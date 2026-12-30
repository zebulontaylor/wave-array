"""Check the benchmark interfaces, unsigned arithmetic and launch alignment."""

import json
from pathlib import Path
import shutil
import subprocess
import unittest

if __package__:
    from .reference import MANIFEST, evaluate
else:
    from reference import MANIFEST, evaluate


ROOT = Path(__file__).resolve().parents[2]


class ReferenceTests(unittest.TestCase):
    def test_full_precision(self):
        cases = {
            "dot4": ({"a": 0xffff, "b": 0xffff}, {"sum": 900}),
            "mul8": ({"a": 255, "b": 255}, {"product": 65025}),
            "add16": ({"a": 0xffff, "b": 0xffff}, {"sum": 131070}),
            "popcount16": ({"data": 0xffff}, {"count": 16}),
            "sum8": ({"data": 0xffffffff}, {"total": 120}),
        }
        self.assertEqual(cases.keys(), MANIFEST.keys())
        for top, (inputs, expected) in cases.items():
            with self.subTest(top=top):
                self.assertEqual(evaluate(top, inputs), expected)

    def test_dot_lanes(self):
        for i in range(4):
            for j in range(4):
                inputs = {"a": 15 << (4 * i), "b": 14 << (4 * j)}
                self.assertEqual(evaluate("dot4", inputs), {"sum": 210 if i == j else 0})

    def test_invalid_inputs(self):
        for inputs in ({"a": 1}, {"a": 1, "b": 2, "c": 0}):
            with self.assertRaises(ValueError):
                evaluate("add16", inputs)
        for value in (-1, 256, 1.5):
            with self.assertRaises(ValueError):
                evaluate("mul8", {"a": value, "b": 0})


@unittest.skipUnless(shutil.which("yosys"), "requires Yosys")
class RTLTests(unittest.TestCase):
    def test_manifest_and_references(self):
        for top, spec in MANIFEST.items():
            with self.subTest(top=top):
                script = [
                    f"read_verilog -sv surfing/kernels/{top}.sv",
                    f"prep -top {top}",
                    "check -assert",
                    "select -assert-none t:*dff* t:*latch* t:$mem*",
                    "write_json /dev/stdout",
                ]
                # Check both ends of the range and each input bit in isolation.
                widths = spec["inputs"]
                zero = dict.fromkeys(widths, 0)
                full = {name: (1 << width) - 1 for name, width in widths.items()}
                cases = [zero, full]
                for name, width in widths.items():
                    cases.extend({**zero, name: 1 << i} for i in range(width))
                for inputs in cases:
                    sets = [f"-set {name} {value}" for name, value in inputs.items()]
                    checks = [f"-prove {name} {value}" for name, value in evaluate(top, inputs).items()]
                    script.append(" ".join(["sat -verify", *sets, *checks]))

                result = subprocess.run(["yosys", "-q", "-p", "; ".join(script)],
                                        cwd=ROOT, check=True, stdout=subprocess.PIPE)
                ports = json.loads(result.stdout)["modules"][top]["ports"]
                actual = [(name, p["direction"], len(p["bits"])) for name, p in ports.items()]
                expected = [(name, direction, width) for direction in ("input", "output")
                            for name, width in spec[direction + "s"].items()]
                self.assertEqual(actual, expected)

    def test_dot4_registered_references(self):
        subprocess.run(["yosys", "-q", "-s", "surfing/kernels/dot4_equiv.ys"],
                       cwd=ROOT, check=True)

    def test_renamed_multiplier(self):
        script = """read_verilog -sv surfing/kernels/mul8.sv
read_verilog -sv <<SV
module scaled(input [4:0] left, right, output matches);
    wire [9:0] value;
    mul8 #(.WIDTH(5)) dut (.a(left), .b(right), .product(value));
    assign matches = value == ({5'b0, left} * {5'b0, right});
endmodule
SV
prep -flatten -top scaled
sat -verify -prove matches 1
"""
        subprocess.run(["yosys", "-q", "-s", "/dev/stdin"], input=script,
                       text=True, cwd=ROOT, check=True)


if __name__ == "__main__":
    unittest.main()
