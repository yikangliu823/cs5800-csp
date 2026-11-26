"""Core solver acceptance and generated-instance tests."""

import copy
import itertools
import random
import unittest

from csp import csp
from csp import problems
from csp import solver


class CoreTests(unittest.TestCase):
    """Check enumerations, propagation, callbacks, and generated models."""

    def test_known_counts_all_configs(self) -> None:
        for config in solver.CONFIGS.values():
            for factory, expected in [
                (lambda: problems.nqueens(8), 92),
                (problems.australia, 18),
                (problems.triangle2, 0),
                (problems.k4_3color, 0),
            ]:
                with self.subTest(
                    config=config, expected=expected, factory=factory
                ):
                    result = solver.backtrack(
                        factory(), count_all=True, **config
                    )
                    self.assertEqual(result.solution_count, expected)
                    self.assertTrue(result.complete)
                    self.assertEqual(result.solved, expected > 0)

    def test_sudoku_unique(self) -> None:
        for level in ["easy", "hard"]:
            for index in range(3):
                c = problems.sudoku(level, index=index)
                r = solver.backtrack(c, count_all=True, **solver.CONFIGS["C5"])
                self.assertEqual(r.solution_count, 1)
                for row in range(9):
                    self.assertEqual(
                        {r.solution[f"r{row}c{col}"] for col in range(9)},
                        set(range(1, 10)),
                    )
                for col in range(9):
                    self.assertEqual(
                        {r.solution[f"r{row}c{col}"] for row in range(9)},
                        set(range(1, 10)),
                    )
                for row, col in itertools.product(range(0, 9, 3), repeat=2):
                    self.assertEqual(
                        {
                            r.solution[f"r{rr}c{cc}"]
                            for rr in range(row, row + 3)
                            for cc in range(col, col + 3)
                        },
                        set(range(1, 10)),
                    )

    def test_restoration(self) -> None:
        c = problems.nqueens(5)
        before = copy.deepcopy(c.domains)
        for cfg in solver.CONFIGS.values():
            a = solver.backtrack(c, count_all=True, **cfg)
            b = solver.backtrack(c, count_all=True, **cfg)
            self.assertEqual(a.solution_count, 10)
            self.assertEqual(c.domains, before)
            for key in [
                "solution",
                "backtracks",
                "assignments",
                "constraint_checks",
                "values_pruned",
            ]:
                self.assertEqual(getattr(a, key), getattr(b, key))

    def test_ac3_independent(self) -> None:
        c = problems.triangle2()
        result = solver.ac3(c)
        self.assertTrue(result.consistent)
        self.assertEqual(result.values_pruned, 0)
        self.assertEqual(solver.backtrack(c).solution_count, 0)
        c = csp.CSP(
            ["a", "b", "c"],
            {"a": {1}, "b": {1, 2}, "c": {1, 2}},
            {"a": {"b"}, "b": {"a", "c"}, "c": {"b"}},
        )
        r = solver.ac3(c)
        self.assertEqual(r.domains, {"a": {1}, "b": {2}, "c": {1}})
        self.assertEqual(r.values_pruned, 2)
        self.assertEqual(c.domains["b"], {1, 2})

    def test_callback_guard(self) -> None:
        def reverse(var, assignment, domains, candidates):
            with self.assertRaises(TypeError):
                assignment["bad"] = 1
            with self.assertRaises(TypeError):
                domains[var] = frozenset()
            return tuple(reversed(candidates))

        for order in ["random", "static", "lcv"]:
            self.assertEqual(
                solver.backtrack(
                    problems.nqueens(4), order=order, count_all=True
                ).solution_count,
                2,
            )
        self.assertEqual(
            solver.backtrack(
                problems.nqueens(4), value_orderer=reverse, count_all=True
            ).solution_count,
            2,
        )
        for fn in [
            lambda *a: [],
            lambda *a: [0, 0, 0, 0],
            lambda *a: [0, 1, 2, 9],
        ]:
            with self.assertRaises(ValueError):
                solver.backtrack(problems.nqueens(4), value_orderer=fn)

    def test_random_local_and_reproducible(self) -> None:
        state = random.getstate()
        a = solver.backtrack(problems.nqueens(8), order="random", seed=7)
        b = solver.backtrack(problems.nqueens(8), order="random", seed=7)
        self.assertEqual(a.solution, b.solution)
        self.assertEqual(a.assignments, b.assignments)
        self.assertEqual(random.getstate(), state)
        self.assertEqual(
            problems.random_graph(8, 12, 3, 4).neighbors,
            problems.random_graph(8, 12, 3, 4).neighbors,
        )

    def test_empty_and_timeout(self) -> None:
        self.assertEqual(
            solver.backtrack(
                csp.CSP([], {}, {}), count_all=True
            ).solution_count,
            1,
        )
        c = csp.CSP(["x"], {"x": set()}, {"x": set()})
        self.assertEqual(solver.backtrack(c).status, "unsatisfiable")
        r = solver.backtrack(problems.nqueens(8), timeout=0)
        self.assertEqual(r.status, "timeout")
        self.assertFalse(r.complete)
        self.assertEqual(r.solution_count, 0)

    def test_small_random_bruteforce(self) -> None:
        for seed in range(5):
            c = problems.random_graph(5, 6, 3, seed)
            expected = sum(
                all(
                    vals[int(u[1:])] != vals[int(v[1:])]
                    for u in c.variables
                    for v in c.neighbors[u]
                )
                for vals in itertools.product(range(3), repeat=5)
            )
            for cfg in solver.CONFIGS.values():
                self.assertEqual(
                    solver.backtrack(c, count_all=True, **cfg).solution_count,
                    expected,
                )

    def test_generators_and_validation(self) -> None:
        c = problems.usa48()
        self.assertEqual(len(c.variables), 48)
        self.assertNotIn("CA", c.neighbors["NY"])
        self.assertIn("CT", c.neighbors["NY"])
        self.assertNotIn("CO", c.neighbors["AZ"])
        self.assertTrue(solver.backtrack(c, **solver.CONFIGS["C5"]).solved)
        self.assertTrue(
            solver.backtrack(problems.sudoku4(), **solver.CONFIGS["C5"]).solved
        )
        for args in [(3, 4, 2, 0), (-1, 0, 2, 0), (3, 1, 0, 0)]:
            with self.assertRaises(ValueError):
                problems.random_graph(*args)
        with self.assertRaises(ValueError):
            problems.nqueens(0)
        with self.assertRaises(ValueError):
            solver.backtrack(problems.australia(), select="bogus")
        with self.assertRaises(ValueError):
            csp.CSP(["x", "y"], {"x": {1}, "y": {1}}, {"x": {"y"}, "y": set()})


if __name__ == "__main__":
    unittest.main()
