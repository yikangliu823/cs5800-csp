"""Audit of E4 and E5: derive the recorded results again by other means.

E4. Every reply is graded again from two strings alone, the prompt that was
sent and the reply that came back. The instance is parsed from the prompt, its
satisfiability is settled by a small solver written here, and a claimed
assignment is checked by a checker written here. None of the grading code of
`e4_llm_direct`, of C's checker or of A's solver is used, so an error in any
of them shows up as a difference.

E5. Every baseline row is produced again by the project solver. Every
model-ordered search is run again from the orderings in its raw log, with no
model call and without the code that ran it. A search that finished must give
the recorded backtracks and assignments and a solution that C's checker
accepts. A search that was abandoned must pass through its logged decisions in
the logged order and find no solution within them. A decision that a run did
not put to the model, because it lay inside a dead end, must have no
candidate that can reach a solution; a search written here checks each one.

The audit says whether the recorded numbers follow from the logs. It cannot
say whether the prompts asked the right question.

Run:
    python -m csp.experiments.e45_audit \\
        --e4 results results/nocert results/k4pair results/e4_scale \\
        --e5 results results/e5_large results/e5_large_r2
"""

from __future__ import annotations

import argparse
import collections
from collections.abc import Mapping, Sequence
import csv
import itertools
import json
import math
import pathlib
import re
import sys

from csp import checker
from csp import problems
from csp import solver

_ASSIGNED = re.compile(r"^Already assigned: (\{.*\})$", re.MULTILINE)
RIGHT = ("correct_solution", "correct_unsat")


def parse_prompt(text: str) -> dict[str, object]:
    """Read an E4 prompt back into variables, domains and constraints.

    Returns a dict with `kind`, `variables`, `domains` and either `pairs`, the
    variable pairs that must differ, or `n` for N-Queens.
    """
    queens = re.search(r"Place (\d+) queens", text)
    if queens:
        n = int(queens.group(1))
        names = [f"Q{column}" for column in range(n)]
        return {
            "kind": "nqueens",
            "n": n,
            "variables": names,
            "domains": {name: list(range(n)) for name in names},
        }
    if text.startswith("Solve this Sudoku"):
        rows = list(
            itertools.takewhile(
                bool, (line.strip() for line in text.split("\n")[1:])
            )
        )
        size = len(rows)
        box = math.isqrt(size)
        if box * box != size or any(len(row) != size for row in rows):
            raise ValueError("the Sudoku grid in the prompt is not square")
        cells = [(r, c) for r in range(size) for c in range(size)]
        domains = {}
        for r, c in cells:
            # A blank is a dot, or a zero in the prompts of the first run.
            given = rows[r][c]
            domains[f"r{r}c{c}"] = (
                list(range(1, size + 1)) if given in "0." else [int(given)]
            )
        pairs = [
            (f"r{a}c{b}", f"r{c}c{d}")
            for (a, b), (c, d) in itertools.combinations(cells, 2)
            if a == c or b == d or (a // box, b // box) == (c // box, d // box)
        ]
        return {
            "kind": "sudoku",
            "variables": list(domains),
            "domains": domains,
            "pairs": pairs,
        }
    if not text.startswith("Variables and their allowed values:"):
        raise ValueError(f"unknown prompt: {text[:60]!r}")
    head, rest = text.split("\n\n", 1)
    domains = {}
    for line in head.split("\n")[1:]:
        name, values = line.strip().split(": ", 1)
        domains[name] = json.loads(values)
    block = rest.split("Pairs:\n", 1)[1].split("\n\n", 1)[0]
    pairs = [
        tuple(line.strip().split("-"))
        for line in block.split("\n")
        if line.strip()
    ]
    if any(len(p) != 2 or set(p) - set(domains) for p in pairs):
        raise ValueError("a pair in the prompt names an unknown variable")
    return {
        "kind": "coloring",
        "variables": list(domains),
        "domains": domains,
        "pairs": pairs,
    }


def completes(n: int, prefix: Sequence[int]) -> bool:
    """Whether queens in these rows of the first columns extend to a board."""
    rows = falling = rising = 0
    for column, row in enumerate(prefix):
        a, b = 1 << (row + column), 1 << (row - column + n)
        if rows >> row & 1 or falling & a or rising & b:
            return False
        rows, falling, rising = rows | 1 << row, falling | a, rising | b

    def place(column: int, rows: int, falling: int, rising: int) -> bool:
        if column == n:
            return True
        for row in range(n):
            a, b = 1 << (row + column), 1 << (row - column + n)
            if rows >> row & 1 or falling & a or rising & b:
                continue
            if place(column + 1, rows | 1 << row, falling | a, rising | b):
                return True
        return False

    return place(len(prefix), rows, falling, rising)


def satisfiable(instance: Mapping[str, object]) -> bool:
    """Decide an instance with a solver that shares no code with the project."""
    if instance["kind"] == "nqueens":
        return completes(int(instance["n"]), ())
    neighbours = collections.defaultdict(set)
    for first, second in instance["pairs"]:
        neighbours[first].add(second)
        neighbours[second].add(first)

    def solve(domains: Mapping[str, frozenset]) -> bool:
        """Propagate fixed values, then branch on the smallest domain."""
        domains = dict(domains)
        queue = [name for name, values in domains.items() if len(values) == 1]
        done = set()
        while queue:
            name = queue.pop()
            if name in done:
                continue
            done.add(name)
            (value,) = domains[name]
            for other in neighbours[name]:
                if value in domains[other]:
                    domains[other] = domains[other] - {value}
                    if not domains[other]:
                        return False
                    if len(domains[other]) == 1:
                        queue.append(other)
        loose = [name for name, values in domains.items() if len(values) > 1]
        if not loose:
            return True
        name = min(loose, key=lambda v: (len(domains[v]), -len(neighbours[v])))
        return any(
            solve({**domains, name: frozenset([value])})
            for value in sorted(domains[name])
        )

    return solve(
        {
            name: frozenset(values)
            for name, values in instance["domains"].items()
        }
    )


def faults(instance: Mapping[str, object], assignment: object) -> list[str]:
    """List what is wrong with a claimed assignment; empty means nothing."""
    if not isinstance(assignment, dict):
        return ["format"]
    domains = instance["domains"]
    found = []
    missing = [name for name in instance["variables"] if name not in assignment]
    if missing:
        found.append("missing")
    if any(name not in domains for name in assignment):
        found.append("unknown")
    off = [
        name
        for name in instance["variables"]
        if name in assignment
        and (
            isinstance(assignment[name], bool)
            or not isinstance(assignment[name], int)
            or assignment[name] not in domains[name]
        )
    ]
    if off:
        found.append("domain")
    if missing or off:
        return found
    if instance["kind"] == "nqueens":
        rows = [assignment[name] for name in instance["variables"]]
        clash = any(
            rows[a] == rows[b] or abs(rows[a] - rows[b]) == b - a
            for a, b in itertools.combinations(range(len(rows)), 2)
        )
    else:
        clash = any(
            assignment[a] == assignment[b] for a, b in instance["pairs"]
        )
    if clash:
        found.append("constraint")
    return found


def grade(instance: Mapping[str, object], truth: bool, reply: str) -> str:
    """Classify one reply with the protocol's outcome names."""
    try:
        answer = json.loads(reply)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", reply, re.DOTALL)
        try:
            answer = json.loads(match.group(0)) if match else None
        except json.JSONDecodeError:
            answer = None
    if not isinstance(answer, dict):
        return "unparseable"
    claim = answer.get("satisfiable")
    if not isinstance(claim, bool):
        return "unparseable"
    if not claim:
        return "false_unsat" if truth else "correct_unsat"
    if not truth:
        return "false_sat"
    if faults(instance, answer.get("assignment")):
        return "invalid_solution"
    return "correct_solution"


def audit_e4(
    directories: Sequence[pathlib.Path],
) -> tuple[collections.Counter, list[str]]:
    """Grade every recorded E4 call again.

    Returns the outcomes found and one line per call whose recorded outcome,
    truth or size differs. Replies cut off at the token cap are recorded as
    `no_answer`, which the reply text alone cannot show, so that outcome is
    accepted where this audit finds `unparseable`.
    """
    outcomes: collections.Counter = collections.Counter()
    differences = []
    truths: dict[str, bool] = {}
    for directory in directories:
        with (directory / "e4.csv").open(encoding="utf-8", newline="") as file:
            rows = list(csv.DictReader(file))
        text = (directory / "e4_raw.jsonl").read_text(encoding="utf-8")
        raw = {}
        for line in text.splitlines():
            record = json.loads(line)
            raw[(record["instance"], int(record["repeat"]))] = record
        if len(raw) != len(rows):
            differences.append(
                f"{directory}: {len(rows)} rows, {len(raw)} logs"
            )
        for row in rows:
            record = raw.get((row["instance"], int(row["repeat"])))
            if record is None:
                differences.append(f"{directory}: {row['instance']} has no log")
                continue
            instance = parse_prompt(record["prompt"])
            if record["prompt"] not in truths:
                truths[record["prompt"]] = satisfiable(instance)
            truth = truths[record["prompt"]]
            mine = grade(instance, truth, record["reply"])
            outcomes[mine] += 1
            same = mine == row["outcome"] or (
                mine == "unparseable" and row["outcome"] == "no_answer"
            )
            if (
                not same
                or ("sat" if truth else "unsat") != row["truth"]
                or len(instance["variables"]) != int(row["n"])
            ):
                differences.append(
                    f"{directory}: {row['instance']} repeat {row['repeat']} "
                    f"recorded {row['outcome']}/{row['truth']}/{row['n']}, "
                    f"found {mine}/{'sat' if truth else 'unsat'}/"
                    f"{len(instance['variables'])}"
                )
    return outcomes, differences


class _Unlogged(Exception):
    """Raised when a search reaches a decision its log does not hold."""


class _Echo:
    """Hand the solver the logged orderings and nothing else."""

    def __init__(self, records: Sequence[Mapping[str, object]]) -> None:
        self.logged = [self._key(record) for record in records]
        self.orders = {
            key: tuple(record["ordered"])
            for key, record in zip(self.logged, records, strict=True)
        }
        self.visited: list[tuple] = []

    @staticmethod
    def _key(record: Mapping[str, object]) -> tuple:
        assigned = record.get("assigned")
        if assigned is None:
            # Logs of the first run carry the state only inside the prompt.
            found = _ASSIGNED.search(str(record["prompt"]))
            assigned = json.loads(found.group(1)) if found else {}
        return (record["variable"], tuple(sorted(assigned.items())))

    def __call__(self, var, assignment, domains, candidates) -> tuple:
        """Return the logged ordering for this state, or stop the search."""
        del domains
        if len(candidates) < 2:
            return tuple(candidates)
        key = (var, tuple(sorted(assignment.items())))
        if key not in self.orders:
            raise _Unlogged
        if key not in self.visited:
            self.visited.append(key)
        return self.orders[key]


def audit_e5(directory: pathlib.Path) -> tuple[int, int, list[str], int]:
    """Derive one E5 run again from its measurement file and raw log.

    Returns the baseline rows produced again, the model-ordered searches run
    again, one line per difference and the spared decisions checked.
    """
    with (directory / "e5.csv").open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    records = [
        json.loads(line)
        for line in (directory / "e5_raw.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip()
    ]
    differences = []
    counters = (
        "backtracks",
        "assignments",
        "constraint_checks",
        "values_pruned",
    )
    baselines = 0
    for row in rows:
        if row["order"] == "llm":
            continue
        stats = solver.backtrack(
            problems.nqueens(int(row["n"])),
            select=row["select"],
            order=row["order"],
            infer=row["infer"],
            seed=int(row["seed"]),
        )
        baselines += 1
        if any(getattr(stats, name) != int(row[name]) for name in counters):
            differences.append(
                f"{directory}: {row['instance']} {row['order']} seed "
                f"{row['seed']} gives other counts now"
            )
    boards = sorted(
        {str(r["instance"]) for r in records}, key=lambda s: int(s[7:])
    )
    spared = 0
    for record in records:
        if not record.get("spared"):
            continue
        spared += 1
        size = int(str(record["instance"])[7:])
        assigned = record["assigned"]
        prefix = [assigned[f"Q{column}"] for column in range(len(assigned))]
        alive = [
            value
            for value in record["candidates"]
            if completes(size, [*prefix, value])
        ]
        if alive or list(record["ordered"]) != list(record["candidates"]):
            differences.append(
                f"{directory}: {record['instance']} was not asked after "
                f"{prefix}, where {alive or 'the order'} could have mattered"
            )
    for board in boards:
        mine = [record for record in records if record["instance"] == board]
        recorded = [
            row
            for row in rows
            if row["instance"] == board and row["order"] == "llm"
        ]
        echo = _Echo(mine)
        model = problems.nqueens(int(board[7:]))
        try:
            stats = solver.backtrack(
                model,
                select="static",
                order="static",
                infer="fc",
                value_orderer=echo,
            )
        except _Unlogged:
            stats = None
        if echo.visited != echo.logged:
            differences.append(
                f"{directory}: {board} does not pass through its logged "
                "decisions in the logged order"
            )
        if stats is None:
            if recorded:
                differences.append(
                    f"{directory}: {board} is recorded as finished but its "
                    "log does not reach a solution"
                )
            continue
        if not recorded:
            differences.append(
                f"{directory}: {board} reaches a solution but is recorded "
                "as abandoned"
            )
        elif (stats.backtracks, stats.assignments) != (
            int(recorded[0]["backtracks"]),
            int(recorded[0]["assignments"]),
        ):
            differences.append(
                f"{directory}: {board} gives {stats.backtracks} backtracks "
                f"now, {recorded[0]['backtracks']} recorded"
            )
        if stats.solution is None or not checker.verify(model, stats.solution):
            differences.append(f"{directory}: {board} has no valid solution")
    return baselines, len(boards), differences, spared


def main() -> None:
    """Run the requested audits and exit non-zero on any difference."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--e4", nargs="*", default=[], type=pathlib.Path)
    parser.add_argument("--e5", nargs="*", default=[], type=pathlib.Path)
    args = parser.parse_args()
    if not args.e4 and not args.e5:
        parser.error("name result directories after --e4 or --e5")
    differences: list[str] = []
    if args.e4:
        outcomes, found = audit_e4(args.e4)
        differences += found
        calls = sum(outcomes.values())
        wrong = calls - sum(outcomes[name] for name in RIGHT)
        print(f"E4: {calls} replies graded again from prompt and reply alone")
        for name, count in sorted(outcomes.items()):
            print(f"  {name:<18}{count:>5}")
        print(f"  wrong answers: {wrong}")
        print(f"  differences from the record: {len(found)}")
    for directory in args.e5:
        baselines, searches, found, spared = audit_e5(directory)
        differences += found
        print(
            f"E5 {directory}: {baselines} baseline rows and {searches} "
            "model-ordered searches derived again"
            + (f", {spared} spared decisions checked" if spared else "")
            + f"; differences: {len(found)}"
        )
    for line in differences:
        print("DIFFERENT:", line)
    print("audit passed" if not differences else "AUDIT FAILED")
    sys.exit(1 if differences else 0)


if __name__ == "__main__":
    main()
