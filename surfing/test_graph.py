"""Arithmetic identities, fanout and level checks for surfing networks."""

import json
from random import Random
import shutil
import unittest

from archive import RESULTS, audit
from graph import WIDTHS, build, reference, verilog
from levels import levels
from patterns import analog, directed
from prove import check_graph, coefficients, check_model


def evaluate(graph, word, seen=None):
    value = [(word >> i) & 1 for i in graph["inputs"]]
    for node in graph["nodes"]:
        inputs = tuple(value[i] for i in node["args"])
        if seen is not None:
            seen.add((node["id"], inputs))
        count = sum(inputs)
        if node["op"] in ("sxor", "sbuf"):
            value.append(count & 1)
        else:
            value.append(int(count >= 2))
    return sum(value[j] << i for i, j in enumerate(graph["outputs"]))


class GraphTests(unittest.TestCase):
    def test_per_dot_spines(self):
        graph = build("tile")
        banks = levels(graph)
        self.assertEqual([bit for bank in banks for bit in bank], list(range(2000)))
        grouped = levels(graph, by_output=True)
        self.assertEqual(grouped[0], graph["inputs"])
        owners = {}
        for original, bank in zip(banks[1:], grouped[1:], strict=True):
            self.assertEqual(sorted(bank), original)
            for i, bit in enumerate(bank):
                owners[bit] = 4 * i // len(bank)
        for n in graph["nodes"]:
            if n["level"] > 1:
                self.assertEqual({owners[a] for a in n["args"]}, {owners[n["id"]]})
        self.assertEqual([owners[b] for b in graph["outputs"]], [i // 10 for i in range(40)])

    def test_all_cell_patterns(self):
        for name, size, count in (("dot4", 20, 1596), ("tile", 29, 6640)):
            graph, seen = build(name), set()
            words = directed(name)
            self.assertEqual(len(words), size)
            self.assertEqual(words[:5], analog(name))
            for word in words:
                self.assertEqual(evaluate(graph, word, seen), reference(name, word))
            self.assertEqual(len(seen), count)
            self.assertEqual(len(seen), sum(1 << len(n["args"]) for n in graph["nodes"]))

    def test_opposite_outputs(self):
        for name in ("dot4", "tile"):
            out = [reference(name, word) for word in analog(name)]
            mask = (1 << WIDTHS[name][1]) - 1
            self.assertEqual(out[1] ^ out[2], mask)
            self.assertEqual(out[3] ^ out[4], mask)

    def test_small_truth_tables(self):
        for name in ("fa", "add2", "mul2"):
            graph = build(name)
            for word in range(1 << WIDTHS[name][0]):
                self.assertEqual(evaluate(graph, word), reference(name, word))

    def test_full_precision(self):
        rng = Random(37)
        for name in ("tile", "dot4"):
            graph = build(name)
            width = len(graph["inputs"])
            for word in [0, (1 << width) - 1] + [rng.getrandbits(width) for _ in range(100)]:
                self.assertEqual(evaluate(graph, word), reference(name, word))
            self.assertEqual(reference(name, (1 << width) - 1),
                             sum(900 << i for i in range(0, len(graph["outputs"]), 10)))

    def test_tile_packing(self):
        terms = coefficients(build("tile"))
        # All 1024 singleton row/column bit pairs include cross-lane zero cases.
        for a in range(32):
            for b in range(32, 64):
                word = (1 << a) | (1 << b)
                self.assertEqual(terms[a, b], reference("tile", word))

    def test_skip_level(self):
        graph = build("fa")
        graph["nodes"][3]["args"][1] = 2
        with self.assertRaisesRegex(ValueError, "bad edge"):
            check_graph(graph)

    def test_early_output(self):
        graph = build("add2")
        graph["outputs"][0] = 4
        with self.assertRaisesRegex(ValueError, "endpoint"):
            check_graph(graph)

    def test_overload(self):
        graph = build("fa")
        graph["nodes"][2]["args"][0] = 0
        with self.assertRaisesRegex(ValueError, "fanout 3"):
            check_graph(graph)

    def test_bad_carry_weight(self):
        graph = build("fa")
        graph["outputs"].reverse()
        with self.assertRaisesRegex(ValueError, "carry weight"):
            coefficients(graph)

    def test_swapped_quadrants(self):
        graph = build("tile")
        baseline = coefficients(graph)
        out = graph["outputs"]
        out[:10], out[10:20] = out[10:20], out[:10]
        self.assertNotEqual(coefficients(graph), baseline)

    @unittest.skipUnless(shutil.which("yosys"), "requires Yosys")
    def test_reversed_rail(self):
        graph = build("fa")
        bad = verilog(graph).replace("g3 (t[0], f[0]", "g3 (f[0], t[0]")
        with self.assertRaisesRegex(ValueError, "wrong a input"):
            check_model(graph, bad)

    def test_archive(self):
        data = json.loads(RESULTS.read_text())
        audit(data)
        data["vcs"]["inputs"]["build/surfing/tile.sv"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "changed CAE"):
            audit(data)


if __name__ == "__main__":
    unittest.main()
