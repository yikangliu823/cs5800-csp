"""Seed classic solver defects and record what the verification layer sees.

Each mutant is an in-memory copy of csp/solver.py with one exact-text
replacement; nothing on disk changes. The defects seeded here that change an
answer or a verdict must turn the known-answer table red. A defect that
changes only the cost of the search keeps every answer, so no answer check
can see it: it is pinned here by its counters instead.
"""

import pathlib
import sys
import tempfile
import types
import unittest
from unittest import mock

from csp import checker
from csp import csp
from csp import problems
from csp import solver
from csp.experiments import known_answers

_SOURCE = pathlib.Path(solver.__file__)
_ROWS = [
    row
    for row in known_answers.KNOWN
    if row.name in ("nqueens_6", "australia", "triangle2", "k4")
]
# Name: (exact text in csp/solver.py, replacement that seeds the defect).
_MUTANTS = {
    # Values pruned by FC or MAC are not put back on backtrack.
    "no_restore": (
        "                self.domains[other].add(candidate)\n",
        "                pass\n",
    ),
    # Variables with equal domains share one set object.
    "shared_domain": (
        "        self.domains = {\n"
        "            name: values.copy() for name, values in "
        "csp.domains.items()\n"
        "        }\n",
        "        shared = {}\n"
        "        self.domains = {\n"
        "            name: shared.setdefault(frozenset(values), set(values))\n"
        "            for name, values in csp.domains.items()\n"
        "        }\n",
    ),
    # An assigned variable keeps its one-value domain after backtracking.
    "singleton_kept": (
        "            self.domains[name] = prior\n",
        "            pass\n",
    ),
    # A value that conflicts with the assignment is tried anyway.
    "no_consistency_guard": (
        "            if not self.check(name, value, self.assignment):\n"
        "                continue\n",
        "            if not self.check(name, value, self.assignment):\n"
        "                pass\n",
    ),
    # The solved flag is set even when no solution was found.
    "always_solved": (
        "    stats.solved = stats.solution is not None\n",
        "    stats.solved = True\n",
    ),
    # The status says solved even when the search found nothing.
    "status_solved": (
        '        stats.status = "solved" if stats.solution_count else '
        '"unsatisfiable"\n',
        '        stats.status = "solved"\n',
    ),
    # At the root the last value is replaced by a second visit of the first.
    "skips_and_repeats": (
        "        for value in self.candidate_values(name):\n",
        "        values = self.candidate_values(name)\n"
        "        if not self.assignment and len(values) > 1:\n"
        "            values = values[:-1] + values[:1]\n"
        "        for value in values:\n",
    ),
    # MRV ranks variables by their original, not their current, domain size.
    "mrv_original_size": (
        "            size = sum(\n"
        "                self.check(name, value, self.assignment)\n"
        "                for value in model.ordered(self.domains[name])\n"
        "            )\n",
        "            size = len(self.csp.domains[name])\n",
    ),
    # AC-3 does not put the affected arcs back on its queue after a deletion.
    "ac3_no_requeue": (
        "                    queue.append(arc)\n",
        "                    pass\n",
    ),
}
_CHANGE_ANSWERS = (
    "no_restore",
    "shared_domain",
    "singleton_kept",
    "no_consistency_guard",
    "always_solved",
    "status_solved",
)
_CHANGE_ONLY_COST = ("mrv_original_size", "ac3_no_requeue")


def _mutant(name: str) -> types.ModuleType:
    """Execute csp/solver.py with one seeded defect as a separate module."""
    old, new = _MUTANTS[name]
    source = _SOURCE.read_text(encoding="utf-8")
    if source.count(old) != 1:
        raise AssertionError(
            f"Mutant {name} no longer applies because csp/solver.py changed. "
            "Derive its snippet again from the new source."
        )
    module = types.ModuleType(f"csp._mutant_{name}")
    code = compile(source.replace(old, new), f"<mutant {name}>", "exec")
    # Dataclasses look their defining module up while the class is created.
    sys.modules[module.__name__] = module
    try:
        exec(code, module.__dict__)  # pylint: disable=exec-used
    finally:
        del sys.modules[module.__name__]
    return module


def _table_passes(engine: types.ModuleType) -> bool:
    """Run four small known-answer rows against the given solver module."""
    with (
        tempfile.TemporaryDirectory() as directory,
        mock.patch.object(known_answers, "solver", engine),
    ):
        return known_answers.run(
            directory, known=_ROWS, backends=[], timeout=30
        )


def _counts(engine: types.ModuleType) -> dict[str, int]:
    """Count 8-Queens solutions with every configuration of a solver."""
    return {
        label: engine.backtrack(
            problems.nqueens(8), count_all=True, **config
        ).solution_count
        for label, config in engine.CONFIGS.items()
    }


class MutantTests(unittest.TestCase):
    """Check which seeded defects the known-answer table can expose."""

    def test_mutation_leaves_the_real_solver_alone(self) -> None:
        before = _SOURCE.read_bytes()
        engine = _mutant("no_restore")
        self.assertIsNot(engine.backtrack, solver.backtrack)
        self.assertEqual(_SOURCE.read_bytes(), before)
        self.assertEqual(set(_counts(solver).values()), {92})
        self.assertTrue(_table_passes(solver))

    def test_defects_that_change_answers_fail_the_table(self) -> None:
        for name in _CHANGE_ANSWERS:
            with self.subTest(mutant=name):
                self.assertFalse(_table_passes(_mutant(name)))

    def test_lost_restoration_needs_a_configuration_that_prunes(self) -> None:
        for name in ("no_restore", "shared_domain"):
            with self.subTest(mutant=name):
                counts = _counts(_mutant(name))
                for label in ("C0", "C1", "C2"):
                    self.assertEqual(counts[label], 92)
                for label in ("C3", "C4", "C5"):
                    self.assertLess(counts[label], 92)

    def test_kept_singleton_loses_solutions_in_every_configuration(
        self,
    ) -> None:
        counts = _counts(_mutant("singleton_kept"))
        self.assertTrue(all(count < 92 for count in counts.values()), counts)

    def test_missing_guard_returns_assignments_the_checker_rejects(
        self,
    ) -> None:
        engine = _mutant("no_consistency_guard")
        for factory in (problems.triangle2, problems.k4_3color):
            with self.subTest(model=factory.__name__):
                model = factory()
                result = engine.backtrack(model)
                self.assertTrue(result.solved)
                kinds = {
                    v.kind for v in checker.violations(model, result.solution)
                }
                self.assertEqual(kinds, {"constraint"})
                self.assertEqual(
                    engine.backtrack(model, count_all=True).solution_count,
                    checker.search_space(model),
                )

    def test_wrong_verdict_fields_keep_the_counts_but_fail_the_table(
        self,
    ) -> None:
        for name in ("always_solved", "status_solved"):
            with self.subTest(mutant=name):
                engine = _mutant(name)
                self.assertEqual(set(_counts(engine).values()), {92})
                result = engine.backtrack(problems.triangle2())
                self.assertIsNone(result.solution)
                self.assertTrue(result.solved or result.status == "solved")

    def test_equal_counts_can_hide_a_search_that_skips_and_repeats(
        self,
    ) -> None:
        engine = _mutant("skips_and_repeats")
        # Reflection maps the skipped solutions onto the repeated ones, so
        # the plain 8-Queens count cannot tell; a restricted first queen can.
        self.assertEqual(_counts(engine)["C0"], 92)
        low = known_answers.model("nqueens_8_low")
        self.assertEqual(checker.brute_force_count(low), 28)
        for label, config in solver.CONFIGS.items():
            with self.subTest(config=label):
                real = solver.backtrack(low, count_all=True, **config)
                self.assertEqual(real.solution_count, 28)
        wrong = engine.backtrack(low, count_all=True)
        self.assertEqual(wrong.solution_count, 4 + 8 + 4)
        (row,) = [r for r in known_answers.KNOWN if r.name == "nqueens_8_low"]
        with (
            tempfile.TemporaryDirectory() as directory,
            mock.patch.object(known_answers, "solver", engine),
        ):
            self.assertFalse(
                known_answers.run(directory, known=[row], backends=[])
            )

    def test_defects_that_change_only_cost_keep_every_answer(self) -> None:
        for name in _CHANGE_ONLY_COST:
            with self.subTest(mutant=name):
                engine = _mutant(name)
                self.assertTrue(_table_passes(engine))
                self.assertEqual(set(_counts(engine).values()), {92})

    def test_defects_that_change_only_cost_show_in_the_counters(self) -> None:
        queens = problems.nqueens(8)

        def searched(engine: types.ModuleType, label: str) -> tuple[int, int]:
            result = engine.backtrack(queens, **engine.CONFIGS[label])
            return result.backtracks, result.assignments

        stale = _mutant("mrv_original_size")
        # Every domain starts with eight values, so the stale rule never
        # prefers one variable and MRV degenerates into the static order.
        self.assertEqual(searched(stale, "C1"), searched(stale, "C0"))
        self.assertLess(searched(solver, "C1"), searched(solver, "C0"))
        weak = _mutant("ac3_no_requeue")
        # Incomplete propagation is still sound, only weaker than real MAC.
        self.assertGreater(searched(weak, "C4"), searched(solver, "C4"))
        self.assertEqual(searched(weak, "C3"), searched(solver, "C3"))

    def test_incomplete_propagation_fails_the_arc_consistency_check(
        self,
    ) -> None:
        chain = csp.CSP(
            ["a", "b", "c"],
            {"a": {0, 1}, "b": {0, 1}, "c": {0}},
            {"a": {"b"}, "b": {"a", "c"}, "c": {"b"}},
        )
        real = solver.ac3(chain)
        self.assertEqual(real.domains, {"a": {0}, "b": {1}, "c": {0}})
        self.assertTrue(checker.arc_consistent(chain, real.domains))
        weak = _mutant("ac3_no_requeue").ac3(chain)
        self.assertTrue(weak.consistent)
        self.assertEqual(weak.domains["a"], {0, 1})
        self.assertFalse(checker.arc_consistent(chain, weak.domains))


if __name__ == "__main__":
    unittest.main()
