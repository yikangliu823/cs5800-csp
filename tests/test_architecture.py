"""Compare the six solver configurations and standalone AC-3 with finite tables.

From the repository root, print the measured summary with
`python -m tests.test_architecture --summary`.
"""

import functools
import itertools
import json
import random
import sys
import unittest

from csp import csp
from csp import solver

SEED = 1601
CASE_COUNT = 100
CONFIG_IDS = ("C0", "C1", "C2", "C3", "C4", "C5")


def _allowed(tables, left, a, right, b):
    return (a, b) in tables[left, right]


def models():
    """Generate irregular graphs, domains and symmetric binary relations."""
    rng = random.Random(SEED)
    values = (0, 2, "a", "1")
    for _ in range(CASE_COUNT):
        names = ["z", "a", "m", "w", "p"][: rng.randrange(6)]
        domains = {
            name: set(rng.sample(values, rng.randrange(5))) for name in names
        }
        neighbors = {name: set() for name in names}
        relations = {}
        for left, right in itertools.combinations(names, 2):
            if rng.randrange(3) == 0:
                continue
            neighbors[left].add(right)
            neighbors[right].add(left)
            pairs = {
                (a, b)
                for a, b in itertools.product(values, repeat=2)
                if rng.randrange(2)
            }
            relations[left, right] = pairs
            relations[right, left] = {(b, a) for a, b in pairs}

        allowed = functools.partial(_allowed, relations)
        yield csp.CSP(names, domains, neighbors, allowed), relations


def reference_solutions(names, domains, relations):
    """Enumerate the Cartesian product directly against the relation tables."""
    solutions = []
    for values in itertools.product(*(domains[name] for name in names)):
        assignment = dict(zip(names, values, strict=True))
        if all(
            (assignment[left], assignment[right]) in pairs
            for (left, right), pairs in relations.items()
        ):
            solutions.append(assignment)
    return solutions


class ArchitectureTests(unittest.TestCase):
    """Compare full search and arc consistency with independent tables."""

    def check_corpus(self):
        """Return measured counts after every comparison succeeds."""
        self.assertEqual(set(solver.CONFIGS), set(CONFIG_IDS))
        totals = {
            "models_checked": 0,
            "satisfiable_models": 0,
            "unsatisfiable_models": 0,
            "empty_models": 0,
            "models_with_empty_initial_domains": 0,
            "reference_solutions": 0,
            "configuration_comparisons": 0,
            "ac3_checks": 0,
            "ac3_wipeouts": 0,
            "unsatisfiable_arc_consistent_models": 0,
        }
        for case_number, (model, relations) in enumerate(models(), start=1):
            label = f"seed {SEED}, model {case_number}"
            initial = {
                name: values.copy() for name, values in model.domains.items()
            }
            expected = reference_solutions(model.variables, initial, relations)
            totals["models_checked"] += 1
            totals[
                "satisfiable_models" if expected else "unsatisfiable_models"
            ] += 1
            totals["empty_models"] += int(not model.variables)
            totals["models_with_empty_initial_domains"] += int(
                any(not values for values in initial.values())
            )
            totals["reference_solutions"] += len(expected)

            for config_id in CONFIG_IDS:
                context = f"{label}, {config_id}"
                result = solver.backtrack(
                    model, count_all=True, **solver.CONFIGS[config_id]
                )
                self.assertTrue(result.complete, context)
                self.assertEqual(result.solution_count, len(expected), context)
                self.assertEqual(result.solved, bool(expected), context)
                self.assertEqual(
                    result.status,
                    "solved" if expected else "unsatisfiable",
                    context,
                )
                if expected:
                    self.assertIn(result.solution, expected, context)
                else:
                    self.assertIsNone(result.solution, context)
                self.assertEqual(model.domains, initial, context)
                totals["configuration_comparisons"] += 1

            closure = solver.ac3(model)
            self.assertEqual(model.domains, initial, label)
            self.assertEqual(set(closure.domains), set(initial), label)
            self.assertTrue(
                all(closure.domains[v] <= initial[v] for v in initial), label
            )
            self.assertEqual(
                closure.consistent, all(closure.domains.values()), label
            )
            for assignment in expected:
                for v, value in assignment.items():
                    self.assertIn(value, closure.domains[v], label)
            if closure.consistent:
                for (left, right), allowed_pairs in relations.items():
                    for value in closure.domains[left]:
                        self.assertTrue(
                            any(
                                (value, b) in allowed_pairs
                                for b in closure.domains[right]
                            ),
                            label,
                        )
            totals["ac3_checks"] += 1
            totals["ac3_wipeouts"] += int(not closure.consistent)
            totals["unsatisfiable_arc_consistent_models"] += int(
                closure.consistent and not expected
            )
        return {"seed": SEED, "configurations": list(CONFIG_IDS), **totals}

    def test_against_exhaustive_reference(self) -> None:
        self.check_corpus()


if __name__ == "__main__":
    if sys.argv[1:] == ["--summary"]:
        print(json.dumps(ArchitectureTests().check_corpus(), indent=2))
    else:
        unittest.main()
