"""Tests for the E3 edge cases and their independent verification."""

import csv
import importlib.util
import json
import pathlib
import tempfile
import unittest
from unittest import mock

from csp import checker
from csp import csp
from csp import problems
from csp import solver
from csp.experiments import e1_ablation
from csp.experiments import e3_edges

_PARITY = pathlib.Path(__file__).resolve().parents[1] / "results/parity.json"


def _read(path: pathlib.Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)
        return list(reader.fieldnames), list(reader)


class EdgeCaseTests(unittest.TestCase):
    """Run E3 once and check its records and hand-derivable counters."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.directory.cleanup)
        cls.output = pathlib.Path(cls.directory.name)
        cls.verified = e3_edges.run(cls.output)
        cls.fields, cls.rows = _read(cls.output / "e3_edges.csv")
        _, cls.states = _read(cls.output / "e3_status.csv")
        _, cls.closures = _read(cls.output / "e3_ac3.csv")

    def measured(self, instance: str, select: str, order: str, infer: str):
        """Return all four counters of one recorded run."""
        (row,) = [
            row
            for row in self.rows
            if (row["instance"], row["select"], row["order"], row["infer"])
            == (instance, select, order, infer)
        ]
        return tuple(int(row[field]) for field in e3_edges.CSV_FIELDS[7:11])

    def counters(self, instance: str, select: str, order: str, infer: str):
        """Return (backtracks, assignments) of one recorded run."""
        (row,) = [
            row
            for row in self.rows
            if (row["instance"], row["select"], row["order"], row["infer"])
            == (instance, select, order, infer)
        ]
        return int(row["backtracks"]), int(row["assignments"])

    def test_records_use_the_shared_schema_and_are_all_verified(self) -> None:
        self.assertTrue(self.verified)
        self.assertEqual(self.fields, e3_edges.CSV_FIELDS)
        self.assertEqual(self.fields, e1_ablation.CSV_FIELDS)
        self.assertEqual(len(self.rows), 78)
        keys = [
            tuple(row[field] for field in e3_edges.STATUS_FIELDS[:5])
            for row in self.rows
        ]
        self.assertEqual(len(set(keys)), 78)
        self.assertEqual(
            keys,
            [
                tuple(state[field] for field in e3_edges.STATUS_FIELDS[:5])
                for state in self.states
            ],
        )
        for record in self.states + self.closures:
            self.assertEqual(record["verified"], "True", record)
        for state in self.states:
            self.assertEqual(state["complete"], "True", state)

    def test_triangle_is_arc_consistent_yet_unsatisfiable(self) -> None:
        closure = self.closures[0]
        self.assertEqual(closure["instance"], "triangle2")
        self.assertEqual(closure["values_pruned"], "0")
        self.assertEqual(closure["arc_consistent"], "True")
        self.assertEqual(closure["reference_count"], "0")
        # Static search tries 2 values of A; under each, 2 of B and 2 of C.
        self.assertEqual(
            self.counters("triangle2", "static", "static", "none"), (5, 10)
        )
        # Propagation inside search needs only the two values of A.
        self.assertEqual(
            self.counters("triangle2", "mrv+degree", "static", "mac"), (1, 2)
        )

    def test_k4_ordering_never_changes_the_search_but_inference_does(
        self,
    ) -> None:
        searched = []
        for infer in ("none", "fc", "mac"):
            group = {
                self.counters("k4", select, order, infer)
                for select in ("static", "mrv", "mrv+degree")
                for order in ("static", "lcv")
            }
            self.assertEqual(len(group), 1, infer)
            searched.append(group.pop())
        # Attempts per level are 3, 9, 18 and 18; nodes 1, 3, 6 and 6 fail.
        self.assertEqual(searched[0], (1 + 3 + 6 + 6, 3 + 9 + 18 + 18))
        self.assertEqual(searched, sorted(searched, reverse=True))
        self.assertGreater(min(searched)[0], 0)
        self.assertEqual(self.closures[1]["values_pruned"], "0")

    def test_tasmania_first_repeats_an_exhausted_mainland(self) -> None:
        for select in ("static", "mrv"):
            for infer in ("none", "fc", "mac"):
                with self.subTest(select=select, infer=infer):
                    first = self.counters(
                        "australia2_T_first", select, "static", infer
                    )
                    last = self.counters(
                        "australia2_T_last", select, "static", infer
                    )
                    # Two colors for Tasmania, then one more failed node.
                    self.assertEqual(first, (2 * last[0] + 1, 2 * last[1] + 2))
                    first = self.counters(
                        "australia_all_T_first", select, "static", infer
                    )
                    last = self.counters(
                        "australia_all_T_last", select, "static", infer
                    )
                    # Last: mainland once, then 3 colors at 6 solutions.
                    mainland = last[1] - 6 * 3
                    self.assertEqual(first[1], 3 * mainland + 3)
                    self.assertEqual(first[0], 3 * last[0])

    def test_tasmania_order_never_changes_the_search_for_one_solution(
        self,
    ) -> None:
        for select in ("static", "mrv", "mrv+degree"):
            for infer in ("none", "fc", "mac"):
                with self.subTest(select=select, infer=infer):
                    first, last = (
                        self.measured(
                            f"australia_T_{position}", select, "static", infer
                        )
                        for position in ("first", "last")
                    )
                    # The full-queue pass after assigning Tasmania first runs
                    # on unreduced mainland domains: 72 checks instead of 18.
                    moved = infer == "mac" and select != "mrv+degree"
                    extra = 72 - 18 if moved else 0
                    self.assertEqual(
                        first, (last[0], last[1], last[2] + extra, last[3])
                    )

    def test_degree_tie_break_defers_the_unconstrained_variable(self) -> None:
        for instance in ("australia2", "australia_all"):
            for infer in ("none", "fc", "mac"):
                with self.subTest(instance=instance, infer=infer):
                    self.assertEqual(
                        self.counters(
                            f"{instance}_T_first", "mrv+degree", "static", infer
                        ),
                        self.counters(
                            f"{instance}_T_last", "mrv+degree", "static", infer
                        ),
                    )

    def test_counters_equal_the_parity_fixtures_of_the_same_runs(self) -> None:
        fixtures = json.loads(_PARITY.read_text(encoding="utf-8"))
        compared = 0
        for fixture in fixtures:
            if fixture["instance"] not in ("triangle2", "k4"):
                continue
            for label, config in fixture["configs"].items():
                (row,) = [
                    row
                    for row in self.rows
                    if row["instance"] == fixture["instance"]
                    and all(row[key] == config[key] for key in config)
                ]
                for field in e3_edges.CSV_FIELDS[7:11]:
                    self.assertEqual(
                        int(row[field]), fixture["results"][label][field]
                    )
                compared += 1
        self.assertEqual(compared, 12)

    def test_summary_reports_the_recorded_numbers(self) -> None:
        text = e3_edges.summarize(self.output)
        self.assertIn("confirmed 82 of 82 results", text)
        self.assertTrue(e3_edges.confirmed(self.output))
        self.assertIn("| triangle2 | 3 | 6 | 0 | 18 | yes | 0 |", text)
        self.assertIn("| none | 6 | 16 | 48 | 48 to 276 | 0 |", text)
        self.assertIn("| static | none | 15 / 7 | 30 / 14 |", text)
        self.assertEqual(
            (self.output / "e3_summary.md").read_text(encoding="utf-8"), text
        )

    @unittest.skipUnless(
        importlib.util.find_spec("matplotlib"), "Optional plotting dependency"
    )
    def test_one_figure_per_edge_case(self) -> None:
        e3_edges.plot(self.output)
        for name in ("e3_triangle.png", "e3_k4.png", "e3_tasmania.png"):
            self.assertGreater((self.output / name).stat().st_size, 10_000)

    @unittest.skipUnless(
        importlib.util.find_spec("matplotlib"), "Optional plotting dependency"
    )
    def test_figures_refuse_records_that_the_replay_contradicts(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            copy = pathlib.Path(directory)
            for name in ("e3_edges.csv", "e3_ac3.csv"):
                text = (self.output / name).read_text(encoding="utf-8")
                (copy / name).write_text(text, encoding="utf-8")
            edges = (copy / "e3_edges.csv").read_text(encoding="utf-8")
            (copy / "e3_edges.csv").write_text(
                edges.replace("False,5,10,10,0", "False,77,99,99,0", 1),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                e3_edges.plot(copy)

    def test_saved_records_decide_the_verdict(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            copy = pathlib.Path(directory)
            for name in ("e3_edges.csv", "e3_status.csv", "e3_ac3.csv"):
                text = (self.output / name).read_text(encoding="utf-8")
                (copy / name).write_text(text, encoding="utf-8")
            self.assertTrue(e3_edges.confirmed(copy))
            status = (copy / "e3_status.csv").read_text(encoding="utf-8")
            (copy / "e3_status.csv").write_text(
                status.replace(",0,True\n", ",0,False\n", 1), encoding="utf-8"
            )
            self.assertFalse(e3_edges.confirmed(copy))
            self.assertIn("confirmed 81 of 82", e3_edges.summarize(copy))
            (copy / "e3_status.csv").write_text(
                status.splitlines()[0] + "\n", encoding="utf-8"
            )
            (copy / "e3_ac3.csv").write_text(
                ",".join(e3_edges.AC3_FIELDS) + "\n", encoding="utf-8"
            )
            self.assertFalse(e3_edges.confirmed(copy))

    def test_result_files_use_plain_newlines(self) -> None:
        for name in ("e3_edges.csv", "e3_status.csv", "e3_ac3.csv"):
            self.assertNotIn(b"\r", (self.output / name).read_bytes(), name)


class JudgeTests(unittest.TestCase):
    """The experiment must refuse results the checker does not confirm."""

    def test_accepts_only_results_the_checker_confirms(self) -> None:
        model = problems.australia()
        good = solver.backtrack(model)
        self.assertTrue(e3_edges.judge(model, good, False, 18))
        counted = solver.backtrack(model, count_all=True)
        self.assertTrue(e3_edges.judge(model, counted, True, 18))
        self.assertFalse(e3_edges.judge(model, counted, True, 17))
        self.assertFalse(e3_edges.judge(model, good, False, 0))
        broken = solver.backtrack(model)
        broken.solution["NT"] = broken.solution["WA"]
        self.assertFalse(e3_edges.judge(model, broken, False, 18))
        unfinished = solver.backtrack(problems.nqueens(8), timeout=0)
        self.assertFalse(
            e3_edges.judge(problems.nqueens(8), unfinished, False, 92)
        )
        missed = solver.Stats(complete=True)
        self.assertFalse(e3_edges.judge(model, missed, False, 18))
        self.assertTrue(e3_edges.judge(problems.triangle2(), missed, False, 0))

    def test_rejects_a_wrong_verdict_field(self) -> None:
        model = problems.australia()
        mislabeled = solver.backtrack(model)
        mislabeled.status = "unsatisfiable"
        self.assertFalse(e3_edges.judge(model, mislabeled, False, 18))
        triangle = problems.triangle2()
        for field, value in (("status", "solved"), ("solved", True)):
            with self.subTest(field=field):
                wrong = solver.backtrack(triangle)
                setattr(wrong, field, value)
                self.assertFalse(e3_edges.judge(triangle, wrong, False, 0))

    def test_ac3_verdict_follows_the_definition(self) -> None:
        triangle = problems.triangle2()
        self.assertTrue(e3_edges.judge_ac3(triangle, solver.ac3(triangle), []))
        empty = {name: set() for name in triangle.variables}
        wipeout = solver.AC3Result(False, empty, 18, 6)
        self.assertFalse(e3_edges.judge_ac3(triangle, wipeout, []))
        miscounted = solver.ac3(triangle)
        miscounted.values_pruned = 5
        self.assertFalse(e3_edges.judge_ac3(triangle, miscounted, []))
        grown = solver.ac3(triangle)
        grown.domains["A"].add(2)
        self.assertFalse(e3_edges.judge_ac3(triangle, grown, []))
        chain = csp.CSP(
            ["a", "b", "c"],
            {"a": {0, 1}, "b": {0, 1}, "c": {0}},
            {"a": {"b"}, "b": {"a", "c"}, "c": {"b"}},
        )
        solutions = list(checker.brute_force_solutions(chain))
        self.assertTrue(e3_edges.judge_ac3(chain, solver.ac3(chain), solutions))
        partial = solver.AC3Result(
            True, {"a": {0, 1}, "b": {1}, "c": {0}}, 9, 1
        )
        self.assertFalse(e3_edges.judge_ac3(chain, partial, solutions))
        unsound = solver.AC3Result(True, {"a": {1}, "b": {1}, "c": {0}}, 9, 2)
        self.assertFalse(e3_edges.judge_ac3(chain, unsound, solutions))
        clash = csp.CSP(
            ["x", "y"], {"x": {1}, "y": {1}}, {"x": {"y"}, "y": {"x"}}
        )
        self.assertTrue(e3_edges.judge_ac3(clash, solver.ac3(clash), []))
        blind = solver.AC3Result(True, {"x": {1}, "y": {1}}, 0, 0)
        self.assertFalse(e3_edges.judge_ac3(clash, blind, []))

    def test_run_fails_when_propagation_misreports(self) -> None:
        real = solver.ac3

        def wrong(model, **options):
            result = real(model, **options)
            result.values_pruned += 5
            return result

        with (
            tempfile.TemporaryDirectory() as directory,
            mock.patch.object(solver, "ac3", wrong),
        ):
            self.assertFalse(e3_edges.run(directory))
            self.assertFalse(e3_edges.confirmed(directory))

    def test_search_tree_rejects_a_replay_that_differs(self) -> None:
        real = solver.backtrack

        def drifting(model, **options):
            result = real(model, **options)
            if options.get("value_orderer") is not None:
                result.constraint_checks += 1
            return result

        with (
            mock.patch.object(solver, "backtrack", drifting),
            self.assertRaises(ValueError),
        ):
            e3_edges.search_tree(problems.triangle2())

    def test_search_tree_replays_the_static_search(self) -> None:
        attempts = e3_edges.search_tree(problems.triangle2())
        self.assertEqual(
            [(a["variable"], a["value"]) for a in attempts],
            [
                ("A", 0),
                ("A", 1),
                ("B", 0),
                ("B", 1),
                ("C", 0),
                ("C", 1),
                ("B", 0),
                ("B", 1),
                ("C", 0),
                ("C", 1),
            ],
        )
        self.assertEqual(
            [a["conflicts"] for a in attempts],
            [[], [], ["A"], [], ["A"], ["B"], [], ["A"], ["B"], ["A"]],
        )
        with self.assertRaises(ValueError):
            e3_edges.search_tree(problems.australia())


if __name__ == "__main__":
    unittest.main()
