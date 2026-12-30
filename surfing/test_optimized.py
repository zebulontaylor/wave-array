"""Check real drivers and integer weights before accepting a shorter schedule."""

from collections import Counter
import json
from random import Random
import unittest

from graph import WIDTHS, build as regular, reference
from levels import levels
from optimized import VARIANTS, bind_inputs, build
from optimized_results import RESULTS, audit
from prove import coefficients


def evaluate(graph, word):
    value = [word >> i & 1 for i in graph.get("input_bits", graph["inputs"])]
    for node in graph["nodes"]:
        count = sum(value[i] for i in node["args"])
        value.append(int(count >= 2) if node["op"] in ("sand", "smaj") else count % 2)
    return sum(value[j] << i for i, j in enumerate(graph["outputs"]))


class ScheduleTests(unittest.TestCase):
    def test_archived_models(self):
        data = json.loads(RESULTS.read_text())
        audit(data)
        data["fused"]["tile"]["depth"] += 1
        with self.assertRaisesRegex(ValueError, "changed fused tile"):
            audit(data)

    def test_physical_cells(self):
        rng = Random(617)
        for name in ("dot4", "tile"):
            baseline = coefficients(regular(name))
            width = WIDTHS[name][0]
            words = [0, (1 << width) - 1, *(rng.getrandbits(width) for _ in range(32))]
            for variant in VARIANTS:
                with self.subTest(variant=variant, name=name):
                    g = build(name, variant)
                    self.assertEqual(coefficients(bind_inputs(g, proof=True)), baseline)
                    for word in words:
                        self.assertEqual(evaluate(g, word), reference(name, word))

    def test_tree_capacity(self):
        for variant in VARIANTS:
            g = build("tile", variant)
            banks = levels(g, by_output=variant != "staggered")
            widths = [len(bank) for bank in banks[1:]]
            self.assertLessEqual(max(widths), 4*64)
            self.assertTrue(all(n % 4 == 0 for n in widths))
            loads = Counter(g["outputs"])
            loads.update(x for n in g["nodes"] for x in n["args"])
            self.assertTrue(all(loads[i] == 2 for i in g["inputs"]))
            self.assertEqual(set(loads.values()), {1, 2})

    def test_rewired_tx(self):
        g = build("tile", "fanout")
        g["input_bits"][0] = 1
        with self.assertRaisesRegex(ValueError, "TX grouping"):
            bind_inputs(g, proof=True)

    def test_overloaded_tx(self):
        g = build("tile", "fused")
        g["nodes"][0]["args"][0] += 1
        with self.assertRaisesRegex(ValueError, "two pins"):
            bind_inputs(g)

    def test_skipped_parity_stage(self):
        g = build("dot4", "fused")
        next(n for n in g["nodes"] if n["op"] == "sxor3")["level"] += 1
        with self.assertRaisesRegex(ValueError, "physical level"):
            bind_inputs(g, proof=True)


if __name__ == "__main__":
    unittest.main()
