"""Tests for the known-answer table and stored-solution verification."""

import csv
import json
import pathlib
import tempfile
import types
import unittest
from unittest import mock

from csp import checker
from csp import problems
from csp import solver
from csp.experiments import known_answers

_RESULTS = pathlib.Path(__file__).resolve().parents[1] / "results"
_GOOD = {"WA": 0, "NT": 1, "SA": 2, "Q": 0, "NSW": 1, "V": 0, "T": 0}


def _read(path: pathlib.Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def _rows(directory: pathlib.Path) -> list[dict[str, str]]:
    path = directory / "known_answers.csv"
    with path.open(encoding="utf-8", newline="") as file:
        assert file.readline().strip().split(",") == known_answers.CSV_FIELDS
    return _read(path)


def _table(known, **options) -> tuple[bool, dict[str, dict[str, str]], str]:
    """Run the table on the given rows; return verdict, records and text."""
    with tempfile.TemporaryDirectory() as directory:
        output = pathlib.Path(directory)
        verdict = known_answers.run(output, known=known, backends=[], **options)
        records = {row["witness"]: row for row in _rows(output)}
        text = (output / "known_answers.md").read_text(encoding="utf-8")
    return verdict, records, text


def _row(name: str) -> known_answers.Known:
    (row,) = [row for row in known_answers.KNOWN if row.name == name]
    return row


def _engine(change) -> types.SimpleNamespace:
    """Wrap the real solver so that each result passes through change()."""

    def backtrack(model, **options):
        return change(solver.backtrack(model, **options), options)

    return types.SimpleNamespace(CONFIGS=solver.CONFIGS, backtrack=backtrack)


class KnownAnswerTests(unittest.TestCase):
    """The table must pass on correct answers and fail on wrong ones."""

    def test_required_rows_all_agree(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = pathlib.Path(directory)
            self.assertTrue(
                known_answers.run(output, required_only=True, timeout=60)
            )
            rows = _rows(output)
            raw = (output / "known_answers.csv").read_bytes()
            text = (output / "known_answers.md").read_text(encoding="utf-8")
        self.assertEqual(
            list(dict.fromkeys(row["instance"] for row in rows)),
            ["nqueens_8", "australia", "triangle2", "k4", "sudoku_easy_1"],
        )
        self.assertTrue(all(row["passed"] == "True" for row in rows))
        self.assertTrue(all(row["tier"] == "required" for row in rows))
        by_witness = {(row["instance"], row["witness"]): row for row in rows}
        self.assertEqual(
            by_witness["nqueens_8", "exhaustive"]["observed"], "92"
        )
        self.assertEqual(by_witness["australia", "solver:C0"]["observed"], "18")
        self.assertEqual(
            by_witness["australia", "first:C5"]["observed"], "accepted"
        )
        self.assertEqual(
            by_witness["sudoku_easy_1", "published"]["observed"], "accepted"
        )
        # Static search cannot finish a 9x9 Sudoku, and a model without a
        # solution has no separate first-solution run.
        self.assertNotIn(("sudoku_easy_1", "solver:C0"), by_witness)
        self.assertNotIn(("triangle2", "first:C0"), by_witness)
        for backend in checker.available_backends():
            self.assertEqual(by_witness["k4", backend]["observed"], "0")
        self.assertNotIn(b"\r", raw)
        self.assertIn("Rows evaluated: 5 of 18 (required rows only).", text)
        self.assertIn("| nqueens_8 | 92 | - | 92 | 92 x6 | accepted x6 |", text)
        self.assertIn("Stored solutions: none re-verified.", text)
        self.assertIn("Verdict: PASS", text)

    def test_every_row_names_a_buildable_instance(self) -> None:
        names = [row.name for row in known_answers.KNOWN]
        self.assertEqual(len(set(names)), len(names))
        self.assertEqual(sum(row.required for row in known_answers.KNOWN), 5)
        for row in known_answers.KNOWN:
            with self.subTest(instance=row.name):
                model = known_answers.model(row.name)
                self.assertTrue(row.configs)
                self.assertLessEqual(set(row.configs), set(solver.CONFIGS))
                if row.solution:
                    self.assertEqual(len(row.solution), len(model.variables))

    def test_instance_names_follow_the_result_files(self) -> None:
        self.assertEqual(len(known_answers.model("nqueens_12").variables), 12)
        self.assertEqual(
            known_answers.model("sudoku_hard_3").metadata["grid"],
            problems.sudoku("hard", index=2).metadata["grid"],
        )
        self.assertEqual(known_answers.model("australia2").domains["T"], {0, 1})
        low = known_answers.model("nqueens_8_low")
        self.assertEqual(low.domains["Q0"], {0, 1, 2})
        self.assertEqual(low.domains["Q1"], set(range(8)))
        for name in ("nqueens_0", "sudoku_easy_4", "sudoku_easy_0", "mystery"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                known_answers.model(name)

    def test_a_wrong_expected_count_fails_the_table(self) -> None:
        wrong = [known_answers.Known("australia", 17, "Deliberately wrong")]
        verdict, records, text = _table(wrong)
        self.assertFalse(verdict)
        for witness in ("exhaustive", "solver:C0", "solver:C5"):
            self.assertEqual(records[witness]["observed"], "18")
            self.assertEqual(records[witness]["passed"], "False")
        self.assertIn("Verdict: FAIL", text)

    def test_a_wrong_published_grid_fails_the_table(self) -> None:
        real = _row("sudoku_easy_1")
        # Exchange two rows of a band: still a valid grid, but not this puzzle.
        other = real.solution[9:18] + real.solution[:9] + real.solution[18:]
        wrong = [
            known_answers.Known(
                real.name,
                1,
                "Deliberately wrong",
                solution=other,
                configs=("C3",),
            )
        ]
        verdict, records, _ = _table(wrong)
        self.assertFalse(verdict)
        self.assertEqual(records["published"]["observed"], "rejected")
        self.assertEqual(records["solver:C3"]["observed"], "1")
        self.assertEqual(records["solver:C3"]["passed"], "False")
        self.assertEqual(records["first:C3"]["observed"], "accepted")
        self.assertEqual(records["first:C3"]["passed"], "False")

    def test_an_unfinished_run_does_not_pass(self) -> None:
        slow = [known_answers.Known("nqueens_7", 40, "OEIS A000170")]
        verdict, records, _ = _table(slow, timeout=0)
        self.assertFalse(verdict)
        self.assertEqual(records["exhaustive"]["passed"], "True")
        for witness in ("solver:C0", "first:C0"):
            self.assertEqual(records[witness]["observed"], "timeout")
            self.assertEqual(records[witness]["passed"], "False")

    def test_a_wrong_verdict_field_fails_the_table(self) -> None:
        rows = [_row("triangle2"), _row("australia")]
        self.assertTrue(_table(rows)[0])

        def claims_solved(result, options):
            del options
            result.solved = True
            return result

        def wrong_status(result, options):
            del options
            result.status = "solved" if result.status != "solved" else "timeout"
            return result

        for change in (claims_solved, wrong_status):
            with (
                self.subTest(change=change.__name__),
                mock.patch.object(known_answers, "solver", _engine(change)),
            ):
                verdict, records, _ = _table(rows[:1])
                self.assertFalse(verdict)
                self.assertEqual(records["solver:C0"]["observed"], "0")
                self.assertEqual(records["solver:C0"]["passed"], "False")

    def test_first_solution_mode_is_checked_on_its_own(self) -> None:
        def finds_nothing(result, options):
            if options.get("count_all"):
                return result
            return solver.Stats(complete=True)

        with mock.patch.object(known_answers, "solver", _engine(finds_nothing)):
            verdict, records, text = _table([_row("nqueens_6")])
        self.assertFalse(verdict)
        self.assertEqual(records["solver:C0"]["passed"], "True")
        self.assertEqual(records["first:C0"]["observed"], "none")
        self.assertEqual(records["first:C0"]["passed"], "False")
        self.assertIn("| nqueens_6 | 4 | - | 4 | 4 x6 | none x6 | FAIL |", text)

    def test_a_run_that_checks_nothing_does_not_pass(self) -> None:
        verdict, records, text = _table([])
        self.assertFalse(verdict)
        self.assertEqual(records, {})
        self.assertIn("Verdict: FAIL (0 of 0 checks agree).", text)

    def test_recorded_table_covers_every_row_and_passes(self) -> None:
        rows = _read(_RESULTS / "known_answers.csv")
        text = (_RESULTS / "known_answers.md").read_text(encoding="utf-8")
        table = [row for row in rows if row["tier"] != "stored"]
        self.assertEqual(
            list(dict.fromkeys(row["instance"] for row in table)),
            [row.name for row in known_answers.KNOWN],
        )
        self.assertTrue(all(row["passed"] == "True" for row in rows))
        total = len(known_answers.KNOWN)
        self.assertIn(f"Rows evaluated: {total} of {total}.", text)
        for row in known_answers.KNOWN:
            ran = [
                record["witness"].split(":")[1]
                for record in table
                if record["instance"] == row.name
                and record["witness"].startswith(("solver:", "first:"))
            ]
            self.assertEqual(set(ran), set(row.configs), row.name)


class StoredSolutionTests(unittest.TestCase):
    """Saved solutions are judged by the checker, not by their producer."""

    def save(self, directory: str, records: list[dict]) -> pathlib.Path:
        """Write one JSON record per line and return the file."""
        path = pathlib.Path(directory) / "saved.jsonl"
        path.write_text(
            "".join(json.dumps(record) + "\n" for record in records),
            encoding="utf-8",
        )
        return path

    def test_accepts_valid_and_rejects_invalid_records(self) -> None:
        records = [
            {"instance": "australia", "solution": _GOOD},
            {"instance": "australia", "solution": {**_GOOD, "NT": 0}},
            {"instance": "triangle2", "solution": None},
            {"instance": "nqueens_4", "solution": {"Q0": 1, "Q1": 3, "Q2": 0}},
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = self.save(directory, records)
            self.assertEqual(
                list(known_answers.stored(path)),
                [
                    ("australia", "saved.jsonl:1", "accepted", True),
                    ("australia", "saved.jsonl:2", "rejected", False),
                    ("nqueens_4", "saved.jsonl:4", "rejected", False),
                ],
            )
            verdict, _, text = _table([], solutions=[path])
        self.assertFalse(verdict)
        self.assertIn(
            "the checker accepted 1 of 3; 1 records hold no solution", text
        )

    def test_valid_records_alone_pass(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = self.save(
                directory, [{"instance": "australia", "solution": _GOOD}]
            )
            verdict, records, _ = _table([], solutions=[path])
        self.assertTrue(verdict)
        self.assertEqual(records["saved.jsonl:1"]["tier"], "stored")

    def test_a_file_with_nothing_to_verify_does_not_pass(self) -> None:
        unsolved = [{"instance": "triangle2", "solution": None}] * 2
        for records in ([], unsolved):
            with (
                self.subTest(records=len(records)),
                tempfile.TemporaryDirectory() as directory,
            ):
                path = self.save(directory, records)
                verdict, saved, text = _table([], solutions=[path])
                self.assertFalse(verdict)
                self.assertEqual(
                    saved["saved.jsonl"]["observed"], "nothing to verify"
                )
                self.assertIn("accepted 0 of 0", text)

    def test_default_file_is_found_beside_the_output_or_in_the_project(
        self,
    ) -> None:
        shared = _RESULTS / "e1_solutions.jsonl"
        with tempfile.TemporaryDirectory() as directory:
            output = pathlib.Path(directory)
            self.assertEqual(known_answers.default_solutions(output), [shared])
            local = output / "e1_solutions.jsonl"
            local.write_text("", encoding="utf-8")
            self.assertEqual(known_answers.default_solutions(output), [local])

    def test_every_stored_e1_solution_is_accepted(self) -> None:
        # E1 records one solution per trial that finished inside its time
        # limit, so the expected number comes from its own status file.
        solved = sum(
            row["status"] == "solved"
            for row in _read(_RESULTS / "e1_status.csv")
        )
        verdicts = list(known_answers.stored(_RESULTS / "e1_solutions.jsonl"))
        self.assertGreater(solved, 0)
        self.assertEqual(len(verdicts), solved)
        self.assertTrue(all(passed for *_, passed in verdicts))


if __name__ == "__main__":
    unittest.main()
