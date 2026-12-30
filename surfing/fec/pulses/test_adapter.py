"""Exercise affine lowering, bit order and the clock-to-pulse guard."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pulses.adapter import lower, model, NOMINAL
from pulses.register import phase, wrapper
from surfing.defer import schedule
from surfing.defer.events import replay

RTL = """
module affine_wave (input wire clk, input wire [3:0] data, output reg [1:0] result);
    reg [3:0] word;
    always @(posedge clk) begin
        word <= data;
        result <= {word[3] ^ word[0] ^ word[2], ~(word[1] ^ word[0])};
    end
endmodule
"""


class TestAdapter(unittest.TestCase):
    def test_truth_table(self):
        g, _ = lower("affine_wave", RTL, (4, 2))

        def expected(word):
            return ((word & 13).bit_count() & 1)*2 + int((word & 3) in (0, 3))

        events = replay(g, schedule(g, NOMINAL), list(range(16)), expected=expected)
        self.assertEqual(events["launches"], 16)
        sv, row = model("affine_wave", RTL, (4, 2))
        self.assertIn("module affine_pulses", sv)
        self.assertEqual(row["outputs"], 2)
        self.assertIn("incorrect launch width", sv)

    def test_reject(self):
        with self.assertRaisesRegex(ValueError, "pin order"):
            lower("affine_wave", RTL, (5, 2))
        with self.assertRaisesRegex(ValueError, "XOR|linear"):
            lower("affine_wave", RTL.replace(" ^ ", " & ", 1), (4, 2))
        with self.assertRaisesRegex(ValueError, "module"):
            lower("../affine_wave", RTL, (4, 2))

    def test_capture(self):
        self.assertEqual([phase(d) for d in (8, 9)], [409, 297])
        for d in (7, 12):
            with self.assertRaisesRegex(ValueError, "guard"):
                wrapper("affine_wave", (4, 2), d)


if __name__ == "__main__":
    unittest.main()
