"""Check symbol packing, reset cancellation and detection of corrupted traces."""

import unittest

import bank
import run
from reference.rs544 import NSYM, alpha


class StreamTests(unittest.TestCase):
    def test_impulses(self):
        for position in range(8):
            digit = 1 << (10 * position)
            four, eight, roots = (int(x, 16) for x in run.kernel(digit).split())
            self.assertEqual(four, alpha(17*(3-position)) if position < 4 else 0)
            self.assertEqual(eight, alpha(17*(7-position)))
            self.assertEqual(run.unpack(roots, NSYM), [alpha(i*(7-position)) for i in range(NSYM)])

    def test_pending_reset(self):
        word = [(0, 1, 0)] * 67 + [(0, 1, 1 << 70)]
        rows = word + [(0, 0, 7), (1, 1, 9)] + word
        actual = list(run.expected(rows, [""]*len(rows)))
        packed = run.pack([1] * NSYM)
        self.assertEqual([x for x in actual if x[0] != "K"],
                         [f"W 139 {packed:075x}", f"P 140 {packed:075x}"])

    def test_checker_detects_mismatch(self):
        clean = ["K 0 row", "W 1 answer", "P 2 answer"]
        for mutant in (clean[:-1], clean + clean[-1:], clean[::-1], [*clean[:-1], "P 2 x"]):
            with self.assertRaises(ValueError):
                run.compare(clean, mutant)

    def test_no_bank_reuse_at_capacity(self):
        # Exactly 17 ticks separate complete groups, so each bank's last
        # read immediately precedes the next group's first read there.
        rows = [(0, 1, i) for i in range(17 * 5)] + [(0, 0, 0)] * 74
        events = list(bank.expected(rows))
        routes = [x.split() for x in events if x.startswith("B ")]
        self.assertEqual(routes[84][2], "f")
        self.assertEqual(int(routes[84][3], 16) & 1023, 0)
        self.assertEqual(int(routes[85][3], 16) & 1023, 68)
        self.assertEqual(sum(x.startswith("W ") for x in events), 5)


if __name__ == "__main__":
    unittest.main()
