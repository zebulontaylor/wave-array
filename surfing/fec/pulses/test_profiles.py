"""Reject a bad period, poisoned margin, bad graph, missing spacer or stale capture."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pulses.projected import profile, require_positive
from pulses.trained import checked, fixture
from pulses.product import register_product


class TestProfiles(unittest.TestCase):
    def test_negative_period(self):
        with self.assertRaisesRegex(ValueError, "reset_margin_ps=.*setup_ps="):
            profile(720)
        model, report = profile(950)
        self.assertEqual(model["latency"], 2)
        for key in ("gap_ps", "input_gap_ps", "reset_margin_ps", "overlap_ps",
                    "width_ps", "setup_ps", "hold_ps"):
            trials = deepcopy(report["margins_ps"])
            trials["0.05"][key] = 0
            with self.assertRaisesRegex(ValueError, key):
                require_positive(trials)

    def test_trained(self):
        graph, fit, holdout = fixture("fec4_wave")
        timing = fit["timing"]
        self.assertEqual(len(holdout), 8)
        self.assertEqual(timing["period_ps"], 720)
        with self.assertRaisesRegex(ValueError, "another graph"):
            checked(graph, dict(timing, graph_sha256="other graph"))
        with self.assertRaisesRegex(ValueError, "misses"):
            checked(graph, dict(timing, receiver_ps=1440))
        bad = deepcopy(timing)
        bad["levels"][0]["pulse_ps"][1] = 1400
        with self.assertRaisesRegex(ValueError, "isolate"):
            checked(graph, bad)

    def test_nominal_product(self):
        _, info = register_product("fec_pow3_wave", period_ps=720, latency=3, nominal=True)
        self.assertTrue(info["nominal"])
        self.assertEqual(info["timing"]["receiver_ps"], 1752)
        with self.assertRaises(ValueError):
            register_product("fec_pow3_wave", period_ps=720, latency=2, nominal=True)


if __name__ == "__main__":
    unittest.main()
