"""Check two-launch coverage with an independent scalar truth-table evaluator."""

import unittest

import graph
import optimized
import transition


def scalar(g, words):
    # Each mask is a truth table indexed by the little-endian input tuple.
    tables = {"sbuf": 0b10, "sand": 0b1000, "sxor": 0b0110,
              "smaj": 0b11101000, "sxor3": 0b10010110}
    cells = [(n["id"], tables[n["op"]], n["args"]) for n in g["nodes"]]
    seen = {i: 0 for i, _, _ in cells}
    last = {}
    results = []
    for word in words:
        bits = [word >> j & 1 for j in g.get("input_bits", g["inputs"])]
        for i, truth, pins in cells:
            now = 0
            for pin in reversed(pins):
                now = 2*now + bits[pin]
            if i in last:
                seen[i] |= 1 << ((last[i] << len(pins)) + now)
            last[i] = now
            bits.append(truth >> now & 1)
        results.append(sum(bits[pin] << j for j, pin in enumerate(g["outputs"])))
    return seen, results


class TransitionTests(unittest.TestCase):
    def test_direction_repeat_and_no_wrap(self):
        g = graph.build("fa")
        # Cell 4 is the majority of the three primary inputs.
        self.assertEqual(transition.histories(g, [7])[4], 0)
        self.assertEqual(transition.histories(g, [7, 3, 3])[4], (1 << 59) | (1 << 27))
        missed = transition.summarize(g, [7, 3, 3], details=True)["missing"]["4"]
        self.assertIn([3, 7], missed)
        self.assertNotIn([7, 3], missed)

    def test_invalid_words(self):
        for bad in ([], [-1], [8], [True]):
            with self.assertRaises(ValueError):
                transition.histories(graph.build("fa"), bad)

    def test_witnesses(self):
        for name, multiplier in (("dot4", 1), ("tile", 4)):
            g = optimized.build(name, "fused")
            pairs = transition.witnesses(name)
            for key, count in (("7_to_3", 18), ("7_to_2", 25), ("c_flips_b_holds", 41)):
                seen, _ = scalar(g, pairs[key])
                cases = [divmod(seen[n["id"]].bit_length() - 1, 8)
                         for n in g["nodes"] if n["op"] == "sxor3"]
                if key == "c_flips_b_holds":
                    hits = sum((old ^ new) & 6 == 4 for old, new in cases)
                else:
                    hits = cases.count((7, int(key[-1])))
                self.assertEqual(hits, count * multiplier)

    def test_all_cells_and_results(self):
        for name in ("dot4", "tile"):
            words = transition.burst(name)
            self.assertEqual(len(words), 324)
            expected = [graph.reference(name, w) for w in words]
            for variant in ("regular", *optimized.VARIANTS):
                g = graph.build(name) if variant == "regular" else optimized.build(name, variant)
                seen, actual = scalar(g, words)
                self.assertEqual(actual, expected)
                self.assertEqual(seen, transition.histories(g, words))
                for node in g["nodes"]:
                    self.assertEqual(seen[node["id"]].bit_count(), 4 ** len(node["args"]))

    @unittest.skipUnless((graph.ROOT.parent / "wave-eda/surfing/native").is_dir(),
                         "requires the native replay word generator")
    def test_reference_streams(self):
        data = transition.compare(details=True)
        for name, misses in (("dot4", (93, 103, 103, 326)), ("tile", (350, 388, 394, 1084))):
            cases = data[name]["cases"]
            for variant, count in zip(("regular", "staggered", "fanout", "fused"), misses):
                record = cases[variant]["native"]
                self.assertEqual(record["launches"], 10240)
                self.assertEqual(record["total"] - record["covered"], count)
                self.assertEqual(sum(map(len, record["missing"].values())), count)
                self.assertEqual(cases[variant]["burst"]["missing"], {})
        fused = data["tile"]["cases"]["fused"]
        self.assertEqual([fused[k]["sxor3"]["seven_to_three"] for k in
                          ("directed", "native", "burst")], [52, 188, 216])


if __name__ == "__main__":
    unittest.main()
