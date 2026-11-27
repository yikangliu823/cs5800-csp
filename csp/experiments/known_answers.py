"""Check the shared solver against answers known from outside the project.

Each row pairs an instance with an answer that is published elsewhere or can
be derived by hand. Every witness must agree with it: the solver in each
listed configuration, both when it enumerates all solutions and when it
stops at the first; the checker's exhaustive enumeration when the instance
is small enough; each installed external solver; and the published solution
when one exists. Every solution a witness returns must also pass the
checker. Solutions saved by other experiments are re-verified the same way.
"""

import argparse
from collections.abc import Iterator, Sequence
import csv
import dataclasses
import json
import pathlib
import re

from csp import checker
from csp import csp
from csp import problems
from csp import solver

CSV_FIELDS = ["instance", "tier", "expected", "witness", "observed", "passed"]
# Static search without inference cannot finish a 9x9 Sudoku (see E1).
_PROPAGATING = ("C1", "C2", "C3", "C4", "C5")
_ESSAY = "Solved grid printed in P. Norvig, Solving Every Sudoku Puzzle"
_TOP95 = "Solved grid printed in P. Norvig, top95solutions.html"
_PROPER = "No published grid; a proper Sudoku has exactly one solution"
_PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]


@dataclasses.dataclass(frozen=True)
class Known:
    """An instance and the answer known independently of this project.

    Attributes:
        name: Instance name understood by model().
        count: Exact number of solutions, or None if only satisfiable.
        source: Where the answer comes from.
        catches: The defect that a mismatch on this row would expose.
        required: Whether the task sheet lists the row.
        solution: Published solution, one digit per variable in order.
        configs: Solver configurations able to finish the instance.
    """

    name: str
    count: int | None
    source: str
    catches: str = ""
    required: bool = False
    solution: str = ""
    configs: tuple[str, ...] = tuple(solver.CONFIGS)


KNOWN = (
    Known(
        "nqueens_8",
        92,
        "OEIS A000170",
        "Pruned values that are not restored on backtrack",
        required=True,
    ),
    Known(
        "australia",
        18,
        "3! mainland colorings times 3 colors for Tasmania",
        "The same defect, on a count that can be derived by hand",
        required=True,
    ),
    Known(
        "triangle2",
        0,
        "An odd cycle has no 2-coloring",
        "A wrong unsatisfiable verdict",
        required=True,
    ),
    Known(
        "k4",
        0,
        "Four mutually adjacent vertices need four colors",
        "A wrong unsatisfiable verdict",
        required=True,
    ),
    Known(
        "sudoku_easy_1",
        1,
        _ESSAY,
        "A wrong model, a wrong solution or a missed second solution",
        required=True,
        solution="483921657967345821251876493548132976729564138"
        "136798245372689514814253769695417382",
        configs=_PROPAGATING,
    ),
    Known("nqueens_4", 2, "OEIS A000170"),
    Known("nqueens_5", 10, "OEIS A000170"),
    Known("nqueens_6", 4, "OEIS A000170"),
    Known("nqueens_7", 40, "OEIS A000170"),
    Known(
        "nqueens_8_low",
        28,
        "First queen in rows 0 to 2: 4 + 8 + 16 of the 92; by enumeration",
        "A search that skips part of the tree and repeats another part",
    ),
    Known("australia2", 0, "Two colors; WA, NT and SA form a triangle"),
    Known("sudoku4", 2, "No published answer; fixed by exhaustive enumeration"),
    Known("usa48", None, "Four color theorem: a planar map is 4-colorable"),
    Known("sudoku_easy_2", 1, _PROPER, configs=_PROPAGATING),
    Known("sudoku_easy_3", 1, _PROPER, configs=_PROPAGATING),
    Known(
        "sudoku_hard_1",
        1,
        _TOP95,
        solution="417369825632158947958724316825437169791586432"
        "346912758289643571573291684164875293",
        configs=_PROPAGATING,
    ),
    Known(
        "sudoku_hard_2",
        1,
        _TOP95,
        solution="527316489896542731314987562172453896689271354"
        "453698217941825673765134928238769145",
        configs=_PROPAGATING,
    ),
    Known(
        "sudoku_hard_3",
        1,
        _TOP95,
        solution="617459823248736915539128467982564371374291586"
        "156873294823647159791385642465912738",
        configs=_PROPAGATING,
    ),
)


def _australia2() -> csp.CSP:
    base = problems.australia()
    domains = {name: {0, 1} for name in base.variables}
    return csp.CSP(base.variables, domains, base.neighbors)


def _nqueens_8_low() -> csp.CSP:
    """Restrict the first queen so that no symmetry maps values to values."""
    base = problems.nqueens(8)
    domains = {**base.domains, "Q0": {0, 1, 2}}
    return csp.CSP(base.variables, domains, base.neighbors, base.constraint)


_NAMED = {
    "australia": problems.australia,
    "australia2": _australia2,
    "nqueens_8_low": _nqueens_8_low,
    "usa48": problems.usa48,
    "triangle2": problems.triangle2,
    "k4": problems.k4_3color,
    "sudoku4": problems.sudoku4,
}


def model(name: str) -> csp.CSP:
    """Build the instance that the result files call by this name.

    Args:
        name: australia, australia2, usa48, triangle2, k4, sudoku4,
            nqueens_N, nqueens_8_low, or sudoku_easy_K and sudoku_hard_K for
            K from 1 to 3.

    Returns:
        A fresh model.

    Raises:
        ValueError: The name is not one of the shared instances.
    """
    if name in _NAMED:
        return _NAMED[name]()
    if match := re.fullmatch(r"nqueens_([1-9]\d*)", name):
        return problems.nqueens(int(match[1]))
    if match := re.fullmatch(r"sudoku_(easy|hard)_([1-3])", name):
        return problems.sudoku(match[1], index=int(match[2]) - 1)
    raise ValueError(f"Unknown instance: {name!r}")


def _agrees(
    instance: csp.CSP,
    solution: object,
    wanted: int,
    published: dict[str, int] | None,
) -> bool:
    """Judge one returned solution: valid, and the published one if known."""
    if wanted == 0:
        return solution is None
    return checker.verify(instance, solution) and (
        published is None or solution == published
    )


def witnesses(
    known: Known, backends: Sequence[str], timeout: float
) -> Iterator[tuple[str, str, bool]]:
    """Yield (witness, observed, passed) for every check of one answer.

    The solver is run in two modes. Enumerating all solutions (witness
    ``solver:``) must give the expected count; this needs an exact count, so
    it is skipped for a row that is only known to be satisfiable. Stopping
    at the first solution (witness ``first:``), the default mode of the
    experiments, must return a solution the checker accepts. Both modes must
    also report the matching ``solved`` and ``status`` fields.

    Args:
        known: Instance and expected answer.
        backends: External solvers to consult.
        timeout: Limit in seconds for each solver run. A run that does not
            finish proves nothing, so it does not pass.
    """
    instance = model(known.name)
    exact = known.count is not None
    wanted = known.count if exact else 1
    published = None
    if known.solution:
        digits = map(int, known.solution)
        published = dict(zip(instance.variables, digits, strict=True))
        accepted = checker.verify(instance, published)
        yield "published", "accepted" if accepted else "rejected", accepted
    if checker.search_space(instance) <= checker.DEFAULT_MAX_ASSIGNMENTS:
        count = checker.brute_force_count(instance)
        yield "exhaustive", str(count), count == wanted if exact else count > 0
    status = "solved" if wanted else "unsatisfiable"
    for label in known.configs if exact else ():
        result = solver.backtrack(
            instance, count_all=True, timeout=timeout, **solver.CONFIGS[label]
        )
        passed = (
            result.complete
            and result.solution_count == wanted
            and result.solved == (wanted > 0)
            and result.status == status
            and _agrees(instance, result.solution, wanted, published)
        )
        observed = str(result.solution_count) if result.complete else "timeout"
        yield f"solver:{label}", observed, passed
    # Without a solution the two modes are the same search, so run it once.
    for label in known.configs if wanted else ():
        result = solver.backtrack(
            instance, timeout=timeout, **solver.CONFIGS[label]
        )
        passed = (
            result.complete
            and result.solution_count == 1
            and result.solved
            and result.status == "solved"
            and _agrees(instance, result.solution, wanted, published)
        )
        if not result.complete:
            observed = "timeout"
        elif result.solution is None:
            observed = "none"
        else:
            valid = checker.verify(instance, result.solution)
            observed = "accepted" if valid else "rejected"
        yield f"first:{label}", observed, passed
    for backend in backends:
        # One more than expected, so that an extra solution would be seen.
        found = checker.external_solutions(
            instance, backend, limit=wanted + exact
        )
        passed = len(found) == wanted and all(
            _agrees(instance, solution, wanted, published) for solution in found
        )
        yield backend, str(len(found)), passed


def stored(path: pathlib.Path) -> Iterator[tuple[str, str, str, bool]]:
    """Re-verify the solutions saved by an experiment, one JSON per line.

    Each record names its instance and holds a solution mapping, or null
    when the run found none. Records without a solution are skipped.

    Yields:
        The instance, a witness label naming the file and line, whether the
        checker accepted the solution, and that verdict as a boolean.
    """
    models: dict[str, csp.CSP] = {}
    with path.open(encoding="utf-8") as file:
        for number, line in enumerate(file, start=1):
            record = json.loads(line)
            if record["solution"] is None:
                continue
            name = record["instance"]
            if name not in models:
                models[name] = model(name)
            accepted = checker.verify(models[name], record["solution"])
            observed = "accepted" if accepted else "rejected"
            yield name, f"{path.name}:{number}", observed, accepted


def _unsolved(path: pathlib.Path) -> int:
    """Count the saved records that hold no solution to verify."""
    with path.open(encoding="utf-8") as file:
        return sum(json.loads(line)["solution"] is None for line in file)


def _cell(records: list[dict[str, object]], prefix: str) -> str:
    """Summarize the observations of one kind of witness in a table cell."""
    chosen = [r for r in records if str(r["witness"]).startswith(prefix)]
    seen = sorted({str(record["observed"]) for record in chosen})
    if not chosen:
        return "-"
    if len(seen) == 1:
        return seen[0] + (f" x{len(chosen)}" if len(chosen) > 1 else "")
    return ", ".join(
        str(record["witness"]).removeprefix(prefix)
        + "="
        + str(record["observed"])
        for record in chosen
    )


def run(
    output: str | pathlib.Path,
    *,
    required_only: bool = False,
    backends: Sequence[str] | None = None,
    timeout: float = 120,
    solutions: Sequence[pathlib.Path] = (),
    known: Sequence[Known] = KNOWN,
) -> bool:
    """Evaluate the known answers, write the table and return the verdict.

    Args:
        output: Results directory for known_answers.csv and known_answers.md.
        required_only: Evaluate only the rows listed by the task sheet.
        backends: External solvers to consult; default: all installed ones.
        timeout: Limit in seconds for each solver run.
        solutions: Saved solution files to re-verify with the checker.
        known: Rows to evaluate.

    Returns:
        Whether every witness agreed with every expected answer. A run that
        checked nothing, or a solution file with nothing to verify, fails.
    """
    output = pathlib.Path(output)
    output.mkdir(parents=True, exist_ok=True)
    if backends is None:
        backends = checker.available_backends()
    records: list[dict[str, object]] = []
    rows = [row for row in known if row.required or not required_only]
    lines = [
        "# Known-answer table",
        "",
        "Generated by `python -m csp.experiments.known_answers`; do not edit.",
        f"Rows evaluated: {len(rows)} of {len(known)}"
        + (" (required rows only)." if required_only else "."),
        "External solvers consulted: " + (", ".join(backends) or "none") + ".",
        "",
        "| Instance | Expected | Published | Exhaustive | All solutions | "
        "First solution | "
        + " | ".join(backends)
        + (" | " if backends else "")
        + "Result |",
        "| --- |" + " ---: |" * (6 + len(backends)),
    ]
    for row in rows:
        expected = "satisfiable" if row.count is None else str(row.count)
        mine = [
            {
                "instance": row.name,
                "tier": "required" if row.required else "extended",
                "expected": expected,
                "witness": witness,
                "observed": observed,
                "passed": passed,
            }
            for witness, observed, passed in witnesses(row, backends, timeout)
        ]
        records.extend(mine)
        cells = [
            row.name,
            expected,
            _cell(mine, "published"),
            _cell(mine, "exhaustive"),
            _cell(mine, "solver:"),
            _cell(mine, "first:"),
            *(_cell(mine, backend) for backend in backends),
            "PASS" if all(record["passed"] for record in mine) else "FAIL",
        ]
        lines.append("| " + " | ".join(cells) + " |")
    lines += ["", "| Instance | Source of the answer | A mismatch exposes |"]
    lines += ["| --- | --- | --- |"]
    lines += [f"| {row.name} | {row.source} | {row.catches} |" for row in rows]
    for path in solutions:
        mine = [
            {
                "instance": name,
                "tier": "stored",
                "expected": "accepted",
                "witness": witness,
                "observed": observed,
                "passed": passed,
            }
            for name, witness, observed, passed in stored(path)
        ]
        good = sum(bool(record["passed"]) for record in mine)
        lines += [
            "",
            f"Stored solutions in {path.name}: the checker accepted {good} of "
            f"{len(mine)}; {_unsolved(path)} records hold no solution.",
        ]
        if not mine:
            # A file that should hold solutions and has none is not a pass.
            mine = [
                {
                    "instance": path.name,
                    "tier": "stored",
                    "expected": "accepted",
                    "witness": path.name,
                    "observed": "nothing to verify",
                    "passed": False,
                }
            ]
        records.extend(mine)
    if not solutions:
        lines += ["", "Stored solutions: none re-verified."]
    with (output / "known_answers.csv").open(
        "w", encoding="utf-8", newline=""
    ) as file:
        writer = csv.DictWriter(
            file, fieldnames=CSV_FIELDS, lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(records)
    agreeing = sum(bool(record["passed"]) for record in records)
    verdict = bool(records) and agreeing == len(records)
    lines += [
        "",
        ("Verdict: PASS" if verdict else "Verdict: FAIL")
        + f" ({agreeing} of {len(records)} checks agree).",
    ]
    (output / "known_answers.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )
    return verdict


def default_solutions(output: pathlib.Path) -> list[pathlib.Path]:
    """Find the E1 solutions beside the output, else in the project results."""
    candidates = [
        output / "e1_solutions.jsonl",
        _PROJECT_ROOT / "results" / "e1_solutions.jsonl",
    ]
    return [path for path in candidates if path.exists()][:1]


def main() -> None:
    """Run the table from the command line and fail loudly on a mismatch."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=pathlib.Path, default=pathlib.Path("results")
    )
    parser.add_argument(
        "--required",
        action="store_true",
        help="evaluate only the five rows of the task sheet",
    )
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument(
        "--no-external",
        action="store_true",
        help="skip the external solvers instead of requiring one",
    )
    parser.add_argument(
        "--solutions",
        type=pathlib.Path,
        nargs="*",
        help="saved solution files to re-verify; default: e1_solutions.jsonl "
        "in --output, else in the project's results directory",
    )
    args = parser.parse_args()
    backends = [] if args.no_external else checker.available_backends()
    if not backends and not args.no_external:
        raise SystemExit(
            "No external solver is installed. Run "
            "`python -m pip install -r requirements-verify.txt`, "
            "or pass --no-external to skip that layer."
        )
    solutions = args.solutions
    if solutions is None:
        solutions = default_solutions(args.output)
    verdict = run(
        args.output,
        required_only=args.required,
        backends=backends,
        timeout=args.timeout,
        solutions=solutions,
    )
    print((args.output / "known_answers.md").read_text(encoding="utf-8"))
    if not verdict:
        raise SystemExit("Known-answer check FAILED: see known_answers.csv")


if __name__ == "__main__":
    main()
