"""Check prescribed-error fixtures against the decoder and corrupt returned records."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from run import cases, fixture, pack, verify
from decoder import decode, key_equation
from reference.rs544 import N, T, mul, syndromes


class CorrectionTests(unittest.TestCase):
    def test_clean_and_correctable_keys(self):
        # The last three inputs deliberately violate the key contract.
        frames = list(cases())
        self.assertEqual(len(frames), 168)
        positions, values, counts = set(), set(), set()
        for index, (locator, evaluator, beats) in enumerate(frames[:-3]):
            with self.subTest(key=index):
                word = [(beat >> (10*i)) & 1023 for beat, _, _ in beats for i in range(8)]
                c, omega, degree = key_equation(syndromes(word))
                scale = locator & 1023
                self.assertEqual(locator, pack(mul(scale, digit) for digit in c))
                self.assertEqual(evaluator, pack(mul(scale, digit) for digit in omega))
                self.assertEqual(degree, sum(roots for _, roots, _ in beats))
                decoded = decode(word)
                self.assertFalse(decoded.failed)
                self.assertEqual(decoded.word, (0,) * N)
                counts.add(degree)
                positions.update(decoded.positions)
                values.update(decoded.magnitudes)
        self.assertEqual(positions, set(range(N)))
        self.assertEqual(values, set(range(1, 1024)))
        self.assertEqual(counts, set(range(T+1)))

    def test_log_mutations(self):
        _, records = fixture()
        header = records[0].split()
        for column in range(1, len(header)):
            fields = header.copy()
            fields[column] = str(int(fields[column], 16) ^ 1)
            self.reject(records[:2], [" ".join(fields), records[1]])
        self.reject(records[:2], records[:1])
        self.reject(records[:2], records[:3])
        self.reject(records[:2], records[1::-1])

    def reject(self, expected, actual):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "eval.log"
            path.write_text("\n".join(actual) + "\n")
            with self.assertRaisesRegex(SystemExit, "eval.log line"):
                verify(expected, path)


if __name__ == "__main__":
    unittest.main()
