"""Check complete words, stage boundaries and the ambiguity outside radius 15."""

from pathlib import Path
from random import Random
import sys
import unittest
from unittest.mock import patch

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

if not __package__ or __package__ == "decoder":
    import decoder
    from reference import annex
    from reference.rs544 import GENERATOR, K, N, NSYM, ORDER, T, alpha, encode, mul, syndromes
else:
    from .. import decoder
    from ..reference import annex
    from ..reference.rs544 import GENERATOR, K, N, NSYM, ORDER, T, alpha, encode, mul, syndromes


def factors(positions):
    """Build a locator from the injected positions without using any syndromes."""
    poly = [1]
    for position in positions:
        x = alpha(N - 1 - position)
        poly = [a ^ mul(x, b) for a, b in zip(poly + [0], [0] + poly)]
    return poly


def virtual_error(exponent):
    """Return the remainder of z^exponent in the parity positions."""
    remainder = [0] * (NSYM - 1) + [1]
    for _ in range(exponent):
        remainder = [a ^ mul(remainder[0], b)
                     for a, b in zip(remainder[1:] + [0], GENERATOR[1:])]
    return [0] * K + remainder


class DecoderTests(unittest.TestCase):
    def round_trip(self, clean, positions, magnitudes):
        positions = list(positions)
        magnitudes = list(magnitudes)
        received = decoder.inject(clean, positions, magnitudes)
        got = decoder.decode(received)
        self.assertFalse(got.failed, got.failure)
        self.assertEqual(got.corrected, len(positions))
        self.assertEqual(got.degree, len(positions))
        self.assertEqual(got.word, tuple(clean))
        self.assertEqual(got.word, tuple(encode(got.word[:K])))
        self.assertEqual(sorted(zip(positions, magnitudes)),
                         list(zip(got.positions, got.magnitudes, strict=True)))
        self.assertEqual(decoder.inject(received, got.positions, got.magnitudes), got.word)
        self.assertEqual(got.locator, tuple(factors(positions) + [0] * (T - len(positions))))
        # Each error contributes e_i times the product of all other factors.
        omega = [0] * T
        for i, magnitude in enumerate(magnitudes):
            for j, c in enumerate(factors(positions[:i] + positions[i+1:])):
                omega[j] ^= mul(magnitude, c)
        self.assertEqual(got.evaluator, tuple(omega))

    def rejection(self, received, reason):
        got = decoder.decode(received)
        self.assertTrue(got.failed)
        self.assertEqual(got.failure, reason)
        self.assertEqual((got.word, got.corrected), (tuple(received), 0))
        self.assertEqual((got.positions, got.magnitudes), ((), ()))

    @unittest.skipUnless(all((annex.CACHE / name).exists() for name in annex.HASHES),
                         "cache the IEEE tables with reference/annex.py --fetch")
    def test_ieee(self):
        words = list(annex.examples())
        self.assertEqual(len(words), 4)
        rng = Random(0x172A544)
        for name, data, word in words:
            self.assertEqual(encode(data), word)
            for weight in range(T + 1):
                with self.subTest(word=name, weight=weight):
                    self.round_trip(word, rng.sample(range(N), weight),
                                    [rng.randint(1, ORDER) for _ in range(weight)])

    def test_disjoint_payloads(self):
        rng = Random(0x800544)
        seen = set()
        for weight in range(T + 1):
            for _ in range(8):
                data = tuple(rng.getrandbits(10) for _ in range(K))
                self.assertNotIn(data, seen)
                seen.add(data)
                self.round_trip(encode(data), rng.sample(range(N), weight),
                                [rng.randint(1, ORDER) for _ in range(weight)])

    def test_position_and_magnitude_sweep(self):
        clean = encode(range(K))
        for start in range(0, ORDER, T):
            indices = range(start, min(start + T, ORDER))
            self.round_trip(clean, [i % N for i in indices], [i + 1 for i in indices])

    def test_boundary_and_zero_discrepancy(self):
        clean = encode([ORDER] * K)
        for start in (0, K - 7, K, N - T):
            self.round_trip(clean, range(start, start + T), [ORDER] * T)
        self.round_trip(clean, [0, N - 1], [513, 513])
        self.assertEqual(syndromes(decoder.inject(clean, [0, N - 1], [513, 513]))[0], 0)

    def test_shortened_positions(self):
        for exponent in (N, N + 1, ORDER - 1):
            received = virtual_error(exponent)
            self.assertEqual(syndromes(received), [alpha(exponent * j) for j in range(NSYM)])
            self.rejection(received, "root count")

    def test_degree_overflow(self):
        clean = encode([513] * K)
        for start in (0, K - 8, N - T - 1):
            received = decoder.overload(iter(clean), range(start, start + T + 1))
            self.assertEqual(syndromes(received)[:T+1], [0] * T + [1])
            self.assertEqual(sum(a != b for a, b in zip(received, clean)), T + 1)
            self.rejection(received, "degree")
        for j in range(T, NSYM):
            s = [0] * NSYM
            s[j] = 1
            self.assertEqual(decoder.key_equation(s)[2], j + 1)

    def test_miscorrection_and_undetected_neighbor(self):
        original = (0,) * N
        neighbor = tuple(encode([0] * (K - 1) + [1]))
        support = [i for i, value in enumerate(neighbor) if value]
        self.assertEqual(len(support), 2 * T + 1)
        for count, target, changes in ((T, original, T), (T + 1, neighbor, T),
                                       (2 * T + 1, neighbor, 0)):
            locations = support[:count]
            received = decoder.inject(original, locations, [neighbor[i] for i in locations])
            result = decoder.decode(received)
            self.assertFalse(result.failed)
            self.assertEqual((result.word, result.corrected), (target, changes))

    def test_bad_key_and_magnitude_mutations(self):
        word = decoder.inject([0] * N, [N - 1], [37])
        for reason, coefficients, value, degree in (
            ("locator", [0], 37, 1),
            ("root count", [1, 1], 37, 2),
            ("repeated root", [1, 0, 1], 37, 2),
            ("zero magnitude", [1, 1], 0, 1),
            ("parity", [1, 1], 36, 1),
        ):
            locator = tuple(coefficients + [0] * (T + 1 - len(coefficients)))
            key = locator, (value,) + (0,) * (T - 1), degree
            with patch.object(decoder, "key_equation", return_value=key):
                self.rejection(word, reason)

    def test_input_contract(self):
        for pos, mag in (([0, 0], [1, 2]), ([-1], [1]), ([N], [1]), ([0], []),
                         ([0], [0]), ([0], [1024]), ([True], [1]), ([1], [1.5])):
            with self.assertRaises(ValueError):
                decoder.inject([0] * N, pos, mag)
        for function, length in ((decoder.decode, N), (decoder.key_equation, NSYM)):
            for values in ([0] * (length - 1), [0] * (length + 1), [1024] * length):
                with self.assertRaises(ValueError):
                    function(values)


if __name__ == "__main__":
    unittest.main()
