"""Check lane order, burst footprints and the serial-to-link interface independently."""

import json
from pathlib import Path
from random import Random
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from channel import markers
from channel.cases import Case, LANE_BITS, cases, evaluate, groups
from channel.lanes import PCS, PAIRED, SAME_PARITY, addresses, burst, deserialize, serialize
from channel.run import check, fixture
from channel.sweep import thresholds, verify_run
from reference import annex
from reference.rs544 import N


def oracle(words, mux):
    # Emit A,B then B,A in eight-symbol stripes before serializing the PCS lanes.
    pcs = [[] for _ in range(32)]
    for flow in range(2):
        a, b = words[2*flow:2*flow+2]
        for start in range(0, 544, 8):
            for j, pair in enumerate(zip(a[start:start+8], b[start:start+8])):
                for i, symbol in enumerate(pair):
                    pcs[16*flow+2*j+i].extend(f"{symbol:010b}"[::-1])
            a, b = b, a
    result = []
    for lanes in mux:
        stream = "".join(bit for step in zip(*(pcs[i] for i in lanes)) for bit in step)
        result.append(int(stream[::-1], 2))
    return result


def unpack(rows):
    return [[(row >> (320*c + 10*i)) & 1023 for row in rows for i in range(32)]
            for c in range(4)]


class LaneTests(unittest.TestCase):
    def test_all_positions_and_round_trip(self):
        rng = Random(172)
        words = [[rng.getrandbits(10) for _ in range(N)] for _ in range(4)]
        for mux in PCS, PAIRED, SAME_PARITY:
            points = [a for path in mux for a in addresses(path)]
            self.assertEqual(sorted(points), [(c, i, b) for c in range(4)
                                              for i in range(N) for b in range(10)])
            stream = oracle(words, mux)
            self.assertEqual(serialize(words, mux), stream)
            self.assertEqual(deserialize(stream, mux), words)
        self.assertEqual(addresses(PAIRED[0])[:4], ((0, 0, 0), (1, 0, 0), (2, 0, 0), (3, 0, 0)))
        self.assertEqual(addresses(PAIRED[0])[40:44], ((1, 8, 0), (0, 8, 0), (3, 8, 0), (2, 8, 0)))
        self.assertEqual(addresses(PAIRED[7])[-1], (2, 543, 9))

    def test_reject_malformed(self):
        zeros = [[0]*544 for _ in range(4)]
        with self.assertRaises(ValueError):
            serialize(zeros, PAIRED[:-1] + (PAIRED[0],))
        with self.assertRaises(ValueError):
            deserialize([0]*7)
        with self.assertRaises(ValueError):
            deserialize([1 << LANE_BITS]*8)
        with self.assertRaises(ValueError):
            Case("bad-lane", PAIRED, {-1: 1}).masks(zeros)
        with self.assertRaises(ValueError):
            Case("bad-window", PCS, {31: burst(679, 2)}, True).masks(zeros)

    @unittest.skipUnless(all((annex.CACHE/f).exists() for f in (*annex.HASHES, markers.MARKERS)),
                         "run surfing/fec/channel/markers.py --fetch for IEEE tables")
    def test_markers_and_annex(self):
        markers.verify()
        words = [word for _, _, word in annex.examples()]
        lanes = oracle(words, PCS)
        expected = markers.table()
        swapped = lanes[16:] + lanes[:16]
        reversed_bits = [int(f"{x:010b}"[::-1], 2) for x in (line & 1023 for line in lanes)]
        for wrong in (swapped, [x ^ (x & 1023) ^ y for x, y in zip(lanes, reversed_bits)],
                      [lanes[1], lanes[0], *lanes[2:]]):
            with self.assertRaisesRegex(ValueError, "alignment marker"):
                markers.check_prefix(wrong, expected)

    def test_bad_marker_table(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work)
            (path/markers.MARKERS).write_text("changed")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                markers.table(cache=path)

    def test_whole_pam4_decisions(self):
        tx = [[0]*N for _ in range(4)]
        for mux, count, expected in ((PAIRED, 282, [15]*4), (PAIRED, 283, [16, 16, 15, 15]),
                                     (SAME_PARITY, 262, [14]*4),
                                     (SAME_PARITY, 263, [16, 14, 14, 14])):
            mask = deserialize([burst(2*18, 2*count)]+[0]*7, mux)
            _, _, failed, weights = evaluate(tx, mask)
            self.assertEqual(bool(failed), max(expected) > 15)
            self.assertEqual(weights, expected)

    def test_edges_and_group_crossings(self):
        for mux, minimum in ((PCS, 292), (PAIRED, 564), (SAME_PARITY, 526)):
            limits = list(thresholds(mux[0]))
            self.assertEqual(min(limits), minimum)
            # Recount the serial bits of selected windows in each group separately.
            width = len(limits)
            for start in (*range(80), width-400, width-10, width-1, limits.index(max(limits))):
                for length in (limits[start]-1, limits[start]):
                    bits = burst(start, length)
                    weights = []
                    for part in (bits & ((1 << width)-1), bits >> width):
                        damage = deserialize([part]+[0]*(len(mux)-1), mux)
                        weights.extend(sum(x != 0 for x in word) for word in damage)
                    self.assertEqual(max(weights), 16 if length == limits[start] else 15)


class LinkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = list(groups())

    def test_masks_and_status(self):
        self.assertEqual(len(self.rows), 24)
        for case, (name, group, weights) in zip(cases(), self.rows, strict=True):
            self.assertEqual(case.name, name)
            sent = oracle(unpack(group.tx), case.mux)
            masks = oracle(unpack(group.error), case.mux)
            for i, value in enumerate(masks):
                window = case.windows.get(i, 0)
                self.assertEqual(value, window & sent[i] if case.drop else window, name)
            for c, weight in enumerate(weights):
                self.assertEqual((group.failed >> c) & 1, int(weight > 15), name)
                self.assertEqual((group.corrected >> (4*c)) & 15, weight if weight <= 15 else 0)
            for tx, error, rx in zip(group.tx, group.error, group.rx, strict=True):
                failed = sum(((1 << 320)-1) << (320*c) for c in range(4) if group.failed >> c & 1)
                self.assertEqual(rx, tx ^ (error & failed))

    def test_archived_trace(self):
        here = Path(__file__).resolve().parent
        run = json.loads((here.parent/"bench/evidence.json").read_text())["runs"]["wave-fec-channel"]
        results = json.loads((here/"results.json").read_text())
        verify_run(results, run)
        for key in ("stimulus_sha256", "expected_trace_sha256"):
            with self.assertRaisesRegex(ValueError, "archived CAE"):
                verify_run(dict(results, **{key: "bad"}), run)

    def test_channel_schedule_and_trace(self):
        frames = [group for _, group, _ in self.rows]
        stimulus, trace = fixture(frames)
        clocks = stimulus.splitlines()[1:]
        self.assertEqual(len(clocks), 775)
        self.assertEqual([int(row.split()[-1], 16) for row in clocks[74:482]],
                         [mask for group in frames for mask in group.error])
        for kind, first in (("T", 73), ("C", 74), ("R", 366)):
            self.assertEqual([int(line.split()[1]) for line in trace if line.startswith(kind)],
                             list(range(first, first+408)))
        with tempfile.TemporaryDirectory() as work:
            path = Path(work)
            (path/"link.hex").write_text(stimulus)
            (path/"simulation.log").write_text("PASS fec_link_tb frames=24\n")
            for wrong in (trace[:-1], trace[1:], [*trace, trace[-1]]):
                (path/"link.log").write_text("\n".join(wrong)+"\n")
                with self.assertRaisesRegex(ValueError, "link.log line"):
                    check(path, stimulus, trace, 24)


if __name__ == "__main__":
    unittest.main()
