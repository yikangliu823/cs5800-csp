"""Tests for E1 experiment records."""

import csv
import pathlib
import tempfile
import unittest

from csp.experiments import e1_ablation


class ExperimentTests(unittest.TestCase):
    """Check the E1 matrix and the CSV representation of a timeout."""

    def test_matrix(self) -> None:
        cases = list(e1_ablation.instances())
        self.assertEqual(len(cases), 14)
        self.assertEqual(len({name for name, _, _ in cases}), 14)

    def test_timeout_rows(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            e1_ablation.run(pathlib.Path(d), timeout=0, only=["australia"])
            with (pathlib.Path(d) / "e1_ablation.csv").open(
                encoding="utf-8", newline=""
            ) as f:
                reader = csv.DictReader(f)
                rows = list(reader)
                self.assertEqual(reader.fieldnames, e1_ablation.CSV_FIELDS)
            self.assertEqual(len(rows), 6)
            with (pathlib.Path(d) / "e1_status.csv").open(
                encoding="utf-8", newline=""
            ) as f:
                states = list(csv.DictReader(f))
            self.assertTrue(all(x["status"] == "timeout" for x in states))
            self.assertTrue(all(x["complete"] == "False" for x in states))


if __name__ == "__main__":
    unittest.main()
