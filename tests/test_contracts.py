"""Regression tests for callbacks, search order and experiment records."""

import contextlib
import json
import multiprocessing
import pathlib
import tempfile
import unittest
from unittest import mock

from csp import csp
from csp import problems
from csp import solver
from csp.experiments import e1_ablation


class SolverContractTests(unittest.TestCase):
    """Exercise public solver contracts on hand-checkable examples."""

    def test_callback_timeout_propagates(self) -> None:
        def unavailable(*args):
            del args
            raise TimeoutError("Ordering service deadline")

        with self.assertRaisesRegex(TimeoutError, "Ordering service"):
            solver.backtrack(problems.nqueens(1), value_orderer=unavailable)

    def test_callback_rejects_non_iterable(self) -> None:
        with self.assertRaises(ValueError):
            solver.backtrack(
                problems.nqueens(1), value_orderer=lambda *args: None
            )

    def test_callback_stops_after_first_extra_candidate(self) -> None:
        def too_many(*args):
            del args
            yield 0
            yield 1
            yield 2
            raise AssertionError("Reading beyond the first extra candidate")

        with self.assertRaises(ValueError):
            solver.backtrack(problems.nqueens(2), value_orderer=too_many)

    def test_boolean_is_not_a_domain_value(self) -> None:
        model = csp.CSP(["x"], {"x": {1}}, {"x": set()})
        with self.assertRaises(ValueError):
            solver.ac3(model, domains={"x": {True}})
        self.assertFalse(e1_ablation.validate(model, {"x": True}))

    def test_mrv_uses_current_legal_values(self) -> None:
        model = csp.CSP(
            ["root", "wide", "narrow"],
            {"root": {0}, "wide": {0, 1}, "narrow": {0, 1}},
            {"root": {"narrow"}, "wide": set(), "narrow": {"root"}},
        )
        result = solver.backtrack(model, select="mrv")
        self.assertEqual(list(result.solution), ["root", "narrow", "wide"])
        self.assertEqual(result.assignments, 4)

    def test_degree_breaks_ties_by_unassigned_neighbors(self) -> None:
        model = problems.graph_coloring(
            ["leaf", "center", "other"],
            [("center", "leaf"), ("center", "other")],
            2,
        )
        self.assertEqual(
            next(iter(solver.backtrack(model, select="mrv").solution)), "leaf"
        )
        self.assertEqual(
            next(iter(solver.backtrack(model, select="mrv+degree").solution)),
            "center",
        )

    def test_generator_variables_are_consumed_once(self) -> None:
        model = csp.CSP(iter(["x"]), {"x": {1}}, {"x": set()})
        self.assertEqual(solver.backtrack(model).solution, {"x": 1})

    def test_deep_singleton_model(self) -> None:
        names = [str(index) for index in range(600)]
        model = csp.CSP(
            names,
            {name: {1} for name in names},
            {name: set() for name in names},
        )
        self.assertEqual(solver.backtrack(model).assignments, 600)

    def test_reordered_variables_apply_to_the_next_solve_and_ac3_call(
        self,
    ) -> None:
        model = problems.australia()
        self.assertEqual(next(iter(solver.backtrack(model).solution)), "WA")
        model.variables.reverse()
        calls = []

        def different(first, value, other, candidate):
            calls.append((first, other))
            return value != candidate

        model.constraint = different
        self.assertTrue(solver.ac3(model).consistent)
        self.assertEqual(calls[0], ("V", "NSW"))
        result = solver.backtrack(model, infer="mac", count_all=True)
        self.assertEqual(next(iter(result.solution)), "T")
        self.assertEqual(result.solution_count, 18)

    def test_partial_solution_survives_callback_exceeding_solver_deadline(
        self,
    ) -> None:
        clock = mock.Mock(return_value=0.0)
        model = csp.CSP(
            ["x", "y"], {"x": {0, 1}, "y": {0}}, {"x": set(), "y": set()}
        )

        def slower_second_branch(var, assignment, domains, candidates):
            del domains
            if var == "y" and assignment["x"] == 1:
                clock.return_value = 2.0
            return candidates

        with mock.patch("time.perf_counter", clock):
            result = solver.backtrack(
                model,
                count_all=True,
                value_orderer=slower_second_branch,
                timeout=1,
            )
        self.assertEqual(result.status, "timeout")
        self.assertFalse(result.complete)
        self.assertTrue(result.solved)
        self.assertEqual(result.solution, {"x": 0, "y": 0})
        self.assertEqual(result.solution_count, 1)
        self.assertEqual(model.domains, {"x": {0, 1}, "y": {0}})

    def test_expired_final_constraint_does_not_count_a_finished_backtrack(
        self,
    ) -> None:
        clock = mock.Mock(return_value=0.0)

        def slow_conflict(*args):
            del args
            clock.return_value = 2.0
            return False

        model = csp.CSP(
            ["x", "y"],
            {"x": {0}, "y": {0}},
            {"x": {"y"}, "y": {"x"}},
            slow_conflict,
        )
        with mock.patch("time.perf_counter", clock):
            result = solver.backtrack(model, timeout=1)
        self.assertEqual(result.status, "timeout")
        self.assertEqual(result.backtracks, 0)

    def test_exact_counters_on_two_variable_search(self) -> None:
        model = csp.CSP(
            ["x", "y"], {"x": {1, 2}, "y": {1}}, {"x": {"y"}, "y": {"x"}}
        )
        for selection, expected in (
            ("static", (4, 4, 0, 1)),
            ("mrv", (3, 8, 0, 0)),
        ):
            with self.subTest(selection=selection):
                result = solver.backtrack(model, select=selection)
                self.assertEqual(
                    (
                        result.assignments,
                        result.constraint_checks,
                        result.values_pruned,
                        result.backtracks,
                    ),
                    expected,
                )


class ExperimentContractTests(unittest.TestCase):
    """Exercise provenance, input validation and worker supervision."""

    def test_source_hashes_are_independent_of_working_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            destination = pathlib.Path(tmp) / "out"
            with (
                contextlib.chdir(tmp),
                mock.patch.object(e1_ablation, "instances", return_value=[]),
            ):
                e1_ablation.run(destination)
            metadata = json.loads(
                (destination / "e1_metadata.json").read_text()
            )
            self.assertIn("csp/solver.py", metadata["source_sha256"])

    def test_invalid_timeout_is_rejected_before_opening_output_files(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            destination = pathlib.Path(tmp) / "out"
            with mock.patch.object(e1_ablation, "instances", return_value=[]):
                for timeout in (-1, float("nan"), float("inf")):
                    with (
                        self.subTest(timeout=timeout),
                        self.assertRaises(ValueError),
                    ):
                        e1_ablation.run(destination, timeout=timeout)
            self.assertFalse(destination.exists())

    def test_watchdog_escalates_if_worker_ignores_termination(self) -> None:
        context = mock.MagicMock()
        receiver = mock.MagicMock()
        context.Pipe.return_value = (receiver, mock.MagicMock())
        receiver.poll.return_value = False
        process = context.Process.return_value
        process.is_alive.return_value = True
        with mock.patch.object(
            multiprocessing, "get_context", return_value=context
        ):
            record = e1_ablation.isolated(("australia",), {}, 0, 0)
        self.assertEqual(record["error"], "hard_timeout")
        process.kill.assert_called_once()
        self.assertTrue(
            all(
                call.kwargs.get("timeout") is not None or call.args
                for call in process.join.call_args_list
            )
        )
