"""Cross-check the schedule search against small columns that allow idle steps."""

from functools import lru_cache
import unittest

import frontier as search


def exhaustive(count, incoming, price):
    @lru_cache(None)
    def visit(step, n):
        if step == 9:
            return {0: 0} if n == 1 else {}
        arriving = incoming[step] if step < len(incoming) else 0
        costs = {}
        for full in range(n // 3 + 1):
            for half in range((n - 3 * full) // 2 + 1):
                next_count = n - 2 * full - half + arriving
                for sent, cost in visit(step + 1, next_count).items():
                    key = sent + full + half
                    total = cost + (step + 1) * full + price * half
                    costs[key] = min(costs.get(key, total), total)
        return costs
    return visit(0, count)


class SearchTests(unittest.TestCase):
    def test_moving_adders_earlier(self):
        for count in range(6):
            for incoming in ((), (1,), (0, 2), (2, 0, 1)):
                for price in (-1, -2):
                    with self.subTest(count=count, incoming=incoming, price=price):
                        costs = {}
                        for cost, ops in search.extend(count, incoming, 10, 1, price):
                            sent = sum(f + h for f, h in ops)
                            costs[sent] = min(costs.get(sent, cost), cost)
                        self.assertEqual(costs, exhaustive(count, incoming, price))

    def test_dominance(self):
        options = {k: search.Plan(v) for k, v in (
            ((1, 1), 4), ((2,), 5), ((0, 2), 4), ((1,), 5), ((0, 1, 1), 3))}
        self.assertEqual(set(dict(search.frontier(options))),
                         {(1, 1), (2,), (1,), (0, 1, 1)})

    def test_tile_bounds(self):
        self.assertEqual(search.earliest(), (3, 4, 5, 6, 7, 8, 9, 10, 11, 11))
        self.assertEqual(search.best(1, -1).cost, 141)
        score = search.best(124, -247).cost
        self.assertEqual(divmod(score, 124), (130, 16))


if __name__ == "__main__":
    unittest.main()
