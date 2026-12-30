"""Check the RX fixture against the software decoder and reject damaged logs."""

from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from decoder import decode
from reference.rs544 import N, T
from rx import projected, roundtrip
from rx.run import HERE, check, fixture, frames


class DecoderBench(unittest.TestCase):
    def test_archived_streams(self):
        archive = json.loads((HERE.parent/"bench/evidence.json").read_text())
        self.assertEqual(archive["compiler"], "Y-2026.03_Full64")
        for job, pulses in (("wave-fec-rx", False), ("wave-fec-rx-pulses", True)):
            files, rows, continuous, stalled = fixture(pulses)
            self.check_run(archive["runs"][job], files, rows, continuous+stalled)
        self.check_run(archive["runs"]["wave-fec-rx-projected"], *projected.fixture())
        body, rows, count = roundtrip.fixture()
        for job in ("wave-fec-roundtrip", "wave-fec-roundtrip-projected"):
            self.check_run(archive["runs"][job], {"roundtrip.hex": body}, rows, count, "roundtrip")

    def check_run(self, entry, files, rows, count, name="rx"):
        self.assertEqual(entry["exit_code"], 0)
        self.assertEqual(entry["markers"], [f"PASS fec_{name}_tb frames={count}"])
        for filename, body in files.items():
            digest = sha256(body.encode()).hexdigest()
            self.assertEqual(entry["inputs"]["build/fec/rx/"+filename], digest)
        expected = sha256(("\n".join(rows)+"\n").encode()).hexdigest()
        self.assertEqual(entry["logs"][name+".log"], expected)

    def test_reference(self):
        coverage = set()
        counts = set()
        failures = set()
        for pulse in (False, True):
            for frame in frames(pulse):
                actual = decode(frame.received)
                self.assertEqual(actual.word, tuple(frame.decoded))
                self.assertEqual(actual.corrected, frame.corrected)
                if frame.fault:
                    self.assertFalse(actual.failed)
                    self.assertTrue(frame.failed)
                else:
                    self.assertEqual(actual.failed, frame.failed)
                    coverage.update(actual.positions)
                    counts.add(actual.corrected)
                    if actual.failed:
                        failures.add(actual.failure)
        self.assertEqual(coverage, set(range(N)))
        self.assertEqual(counts, set(range(T+1)))
        self.assertEqual(failures, {"degree", "root count"})

    def test_log_rejects_mutations(self):
        _, rows, _, _ = fixture(False)
        index = next(i for i, row in enumerate(rows) if int(row.split()[1], 16) & (1 << 86))
        with tempfile.TemporaryDirectory() as work:
            path = Path(work)/"rx.log"

            def write(trace):
                path.write_text("\n".join(trace)+"\n")

            write(rows)
            check(rows, path)
            for column, bit in ((1, 0), (1, 85), (2, 87), (2, 86)):
                fields = rows[index].split()
                fields[column] = f"{int(fields[column], 16) ^ (1 << bit):022x}"
                corrupt = rows.copy()
                corrupt[index] = " ".join(fields)
                write(corrupt)
                with self.assertRaises(ValueError):
                    check(rows, path)
            for corrupt in (rows[:-1], [*rows, rows[-1]], [rows[1], rows[0], *rows[2:]]):
                write(corrupt)
                with self.assertRaises(ValueError):
                    check(rows, path)


if __name__ == "__main__":
    unittest.main()
