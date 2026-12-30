"""Check the Ethernet codec using polynomial arithmetic independent of its tables."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

if __package__:
    from . import annex
    from .rs544 import GENERATOR, K, N, NSYM, ORDER, SHORTEN, alpha, encode, mul, syndromes
    from .vectors import vectors
else:
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from reference import annex
    from reference.rs544 import GENERATOR, K, N, NSYM, ORDER, SHORTEN, alpha, encode, mul, syndromes
    from reference.vectors import vectors


def product(a, b):
    result = 0
    for bit in range(10):
        if b >> bit & 1:
            result ^= a << bit
    while result >> 10:
        result ^= 0x409 << (result.bit_length() - 11)
    return result


def remainder(data):
    # g30..g0 from the impulse response of the published code.
    parity = [0] * NSYM
    for digit in data:
        feedback = digit ^ parity[0]
        parity = [x ^ product(feedback, g) for x, g in zip(parity[1:] + [0], GENERATOR[1:])]
    return parity


class ReferenceTests(unittest.TestCase):
    def test_polynomial_basis(self):
        self.assertEqual({alpha(i) for i in range(ORDER)}, set(range(1, 1024)))
        self.assertEqual(alpha(10), 9)
        self.assertEqual(alpha(-1), 516)
        for a in range(1024):
            for j in range(10):
                self.assertEqual(mul(a, 1 << j), product(a, 1 << j))

    def test_last_impulse_and_shortening(self):
        # A final 1 multiplied by z^30 has remainder g(z) - z^30.
        expected = [575, 552, 187, 230, 552, 1, 108, 565, 282, 249, 593, 132, 94, 720,
                    495, 385, 942, 503, 883, 361, 788, 610, 193, 392, 127, 185, 158, 128, 834, 523]
        self.assertEqual(encode([0] * (K - 1) + [1])[K:], expected)
        self.assertEqual(SHORTEN, 479)
        self.assertEqual(remainder([0] * 479 + list(range(K))), encode(range(K))[K:])

    def test_error_response(self):
        # Superpose the individual error contributions at each root.
        for name, clean, received, actual in vectors():
            changes = [(N - 1 - i, x ^ y) for i, (x, y) in enumerate(zip(clean, received)) if x != y]
            expected = [0] * NSYM
            for power, delta in changes:
                for i in range(NSYM):
                    expected[i] ^= product(delta, alpha(power * i))
            self.assertEqual(actual, expected, name)
            if name == "same_delta":
                self.assertEqual(actual[0], 0)
                self.assertTrue(any(actual[1:]))

    def test_order_and_root_controls(self):
        clean = encode(range(K))
        self.assertTrue(any(syndromes(clean[::-1])))
        self.assertTrue(any(syndromes([int(f"{x:010b}"[::-1], 2) for x in clean])))
        value = 0
        for digit in clean:
            value = product(value, alpha(30)) ^ digit
        self.assertNotEqual(value, 0)

    def test_input_contract(self):
        for func, count in ((encode, K), (syndromes, N)):
            for argument in ([0] * (count + 1), [0] * (count - 1),
                             [-1] * count, [1024] * count, [1.0] * count):
                with self.assertRaises(ValueError):
                    func(argument)

    def test_reject_modified_tables(self):
        with TemporaryDirectory() as directory:
            cache = Path(directory)
            (cache / annex.INPUTS).write_text("modified")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                list(annex.examples(cache=cache))

    @unittest.skipUnless(all((annex.CACHE / name).exists() for name in annex.HASHES),
                         "run surfing/fec/reference/annex.py --fetch to cache the IEEE tables")
    def test_ieee_tables(self):
        cases = list(annex.examples())
        self.assertEqual(len(cases), 4)
        for name, data, word in cases:
            self.assertEqual(encode(data), word, name)
            self.assertEqual(remainder(data), word[K:], name)
            self.assertEqual(syndromes(word), [0] * NSYM, name)


if __name__ == "__main__":
    unittest.main()
