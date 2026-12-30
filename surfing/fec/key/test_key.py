"""Cross-check the key oracle and reject corrupt response records."""

import unittest

if __package__:
    from .run import T, cases, check_row, mul, normalized, pack
else:
    from run import T, cases, check_row, mul, normalized, pack
from decoder import key_equation, overload
from reference.rs544 import N, syndromes


class KeyTests(unittest.TestCase):
    def test_software_decoder(self):
        seen = set()
        for i,s in enumerate(cases()):
            level, c, omega = normalized(s)
            seen.add(level)
            locator, evaluator, degree = key_equation(s)
            self.assertEqual(level, degree, i)
            self.assertEqual(tuple(c), locator, i)
            self.assertEqual(tuple(omega), evaluator, i)
        self.assertEqual(seen, set(range(31)))

    def test_overflow(self):
        s = syndromes(overload([0]*N))
        self.assertEqual(normalized(s)[0], T+1)
        expected = (60, *normalized(s))
        check_row("60 1 16 0 0", expected)
        with self.assertRaises(ValueError):
            check_row("60 0 16 0 0", expected)

    def test_corrupt_log(self):
        # A single error at the last symbol gives S[j] = 7 for all j.
        # Its normalized locator is 1 + z and its evaluator is 7.
        record = normalized([7]*30)
        self.assertEqual(record, (1, [1, 1]+[0]*14, [7]+[0]*14))
        want = (69, *record)
        row = ["69", "0", "1", f"{pack([21,21]):040x}", f"{mul(7,21):038x}"]
        check_row(" ".join(row), want)
        for index, wrong in enumerate(["70", "1", "2", "1", "7"]):
            broken = row.copy()
            broken[index] = wrong
            with self.assertRaises(ValueError):
                check_row(" ".join(broken), want)
        with self.assertRaises(ValueError):
            check_row("69 0 1 0 0", want)


if __name__ == "__main__":
    unittest.main()
