"""Check that incomplete configurations remain visible in exported figures."""

import importlib.util
import pathlib
import shutil
import tempfile
import unittest
from unittest import mock

from csp.experiments import e1_ablation


@unittest.skipUnless(
    importlib.util.find_spec("matplotlib"), "Optional plotting dependency"
)
class PlotTests(unittest.TestCase):
    """Check bounds and labels on the two E1 figures."""

    def test_all_configuration_positions_and_labels_are_visible(self) -> None:
        import matplotlib.pyplot as plt  # pylint: disable=import-outside-toplevel

        source = pathlib.Path(__file__).resolve().parents[1] / "results"
        with tempfile.TemporaryDirectory() as directory:
            destination = pathlib.Path(directory)
            for filename in ("e1_ablation.csv", "e1_status.csv"):
                shutil.copyfile(source / filename, destination / filename)
            original_close = plt.close
            try:
                with mock.patch.object(plt, "close"):
                    e1_ablation.plot(destination)
                figures = [plt.figure(number) for number in plt.get_fignums()]
                panels = next(fig for fig in figures if len(fig.axes) == 16)
                for axis in panels.axes:
                    if not axis.get_visible():
                        continue
                    left, right = axis.get_xlim()
                    self.assertLess(left, 0)
                    self.assertGreater(right, 5)
                    for label in axis.texts:
                        self.assertLess(
                            label.get_position()[1], axis.get_ylim()[1]
                        )
                for filename in ("e1_ablation.png", "e1_nqueens.png"):
                    self.assertGreater(
                        (destination / filename).stat().st_size, 1000
                    )
            finally:
                original_close("all")
