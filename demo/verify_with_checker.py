"""Verify every solution of the JS port with C's independent checker.

Run from the repository root after `node demo/export_solutions.mjs`:
    python3 -m demo.verify_with_checker   (or: python3 demo/verify_with_checker.py)

Uses csp.checker (which never imports the solver) and csp.problems only. Checks:
  1. every first solution verifies, and "unsatisfiable" only where brute force finds 0;
  2. under count_all, every enumerated solution verifies, none repeats, and the
     count equals brute-force enumeration (8-queens: the known answer 92);
  3. every guided-scene solution (including the manual branch) verifies.
"""

import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from csp import checker  # noqa: E402
from csp import problems  # noqa: E402

MODELS = {
    "australia": problems.australia,
    "nqueens8": lambda: problems.nqueens(8),
    "triangle2": problems.triangle2,
    "k4": problems.k4_3color,
    "random_5_6_3_7": lambda: problems.random_graph(5, 6, 3, 7),
}
KNOWN = {"nqueens8": 92}  # brute force over 8^8 assignments is too slow here


def main() -> int:
    root = pathlib.Path(__file__).resolve().parent.parent
    data = json.loads((root / "results" / "b_solutions.json").read_text())
    models = {name: make() for name, make in MODELS.items()}
    truth = {
        name: KNOWN.get(name) if name in KNOWN else checker.brute_force_count(model)
        for name, model in models.items()
    }
    failures = []

    for row in data["first"]:
        model, sol = models[row["instance"]], row["solution"]
        if sol is None:
            if truth[row["instance"]] != 0:
                failures.append(f"{row['instance']} {row['config']}: no solution, but {truth[row['instance']]} exist")
        elif not checker.verify(model, sol):
            failures.append(f"{row['instance']} {row['config']}: first solution fails: {checker.violations(model, sol)[:2]}")

    enumerated = 0
    for row in data["all"]:
        model, sols = models[row["instance"]], row["solutions"]
        enumerated += len(sols)
        bad = [s for s in sols if not checker.verify(model, s)]
        distinct = {tuple(sorted(s.items())) for s in sols}
        if bad:
            failures.append(f"{row['instance']} {row['config']}: {len(bad)} enumerated solutions fail")
        if len(distinct) != len(sols):
            failures.append(f"{row['instance']} {row['config']}: duplicate solutions")
        if not (row["count"] == len(sols) == truth[row["instance"]]):
            failures.append(f"{row['instance']} {row['config']}: count {row['count']}, listed {len(sols)}, truth {truth[row['instance']]}")

    for row in data["scenes"]:
        model, sol = models[row["instance"]], row["solution"]
        if sol is None:
            if truth[row["instance"]] != 0:
                failures.append(f"scene {row['scene']}: no solution, but {truth[row['instance']]} exist")
        elif not checker.verify(model, sol):
            failures.append(f"scene {row['scene']}: solution fails")

    print(f"truth (brute force / known): {truth}")
    print(f"checked {len(data['first'])} first solutions, {enumerated} enumerated solutions, {len(data['scenes'])} scenes")
    for line in failures:
        print("FAIL", line)
    print("FAIL" if failures else "PASS: every JS solution verifies with csp/checker.py; counts equal brute force")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
