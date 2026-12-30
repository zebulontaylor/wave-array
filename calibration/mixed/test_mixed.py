"""Check decoder generation independently of placement or simulation."""

import json
from pathlib import Path
import runpy
import tempfile
import unittest


api = runpy.run_path(str(Path(__file__).with_name("check.py")))
base = api["BASE"]
presets = base.parents[2] / "wave-eda/calibration/pvt"


class MixedDecoder(unittest.TestCase):
    def test_original_sources(self):
        table = json.loads((presets / "table.json").read_text())
        table["entries"].reverse()
        for name, source in api["sources"](table).items():
            self.assertEqual(source, (base / name).read_text())
        self.assertEqual(api["oracle"](table), (base / "formal.sv").read_text())

    def test_largest_code_and_last_capture(self):
        table = dict(reference_ps=10000, hold_cycles=13, feasible=True,
                     entries=[dict(clk_code=15, counts=[1, 2, 3, 10])])
        self.assertIn("20'hf_123a", api["sources"](table)["pvt_decode.sv"])
        self.assertIn("40'h137777777f: expected = 15;", api["oracle"](table))

    def test_invalid_rows(self):
        for change in [dict(feasible=False), dict(hold_cycles=12), dict(reference_ps=9999),
                       dict(entries=[]), dict(clk_code=0), dict(clk_code=16), dict(clk_code=2),
                       dict(counts=[1, 1, 1, 2]), dict(counts=[2, 1, 1, 1]),
                       dict(counts=[1, 1, 3, 11])]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                table = json.loads((presets / "table.json").read_text())
                target = table if change.keys() <= table.keys() else table["entries"][0]
                target.update(change)
                api["sources"](table)

    def test_cannot_share_a_decoder(self):
        with tempfile.TemporaryDirectory() as work:
            output = Path(work) / "rtl"
            with self.assertRaisesRegex(ValueError, "different decoder"):
                api["check"]([presets / "table.json", presets / "tap4.json"], write=output)
            self.assertFalse(output.exists())
