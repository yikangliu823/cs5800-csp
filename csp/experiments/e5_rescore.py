"""Score the ordering decisions an E5 run logged against exact ground truth.

E5 reports one number per solve: backtracks. That number cannot say why a run
went well or badly. This module replays every decision the model was asked to
make and counts, with a search written independently of the project solver, the
complete solutions behind each candidate value. From that it reports whether
the model's first choice could still reach a solution, how often chance would
have managed the same, and what LCV and static ordering pick in the same state.

It also prices every wrong first choice. Proving that nothing lies behind a
value costs the same number of backtracks whatever order is used inside that
dead end, so the cost is a property of the choice. The costs of a search's
wrong first choices add up to its backtracks exactly, and for a search that
was abandoned they give a lower bound that no longer depends on where it
stopped.

A run made with `--spare-dead-ends` logs the decisions it did not put to the
model. They are checked against the candidate rule like the others and left
out of the scores. For such a search the decisions asked and the decisions
spared must add up to the decisions a search that asks everywhere needs, and
the summary says whether they do.

When several runs searched the same board, a last table gives each board's
searches together and ranks them among the random orders.

Two further commands need no model call and exist so that a prediction for a
larger board can be written down before the paid run:

`--profile` walks random live paths and describes the decision met at each
depth: how many candidates there are and how many of them are dead ends.

`--predict` runs the project solver with a stand-in orderer that is right only
where an account of E6 says the model is right, and reports the backtracks
each account predicts. Two accounts fit E6 and disagree on larger boards.

Run:
    python -m csp.experiments.e5_rescore --self-check
    python -m csp.experiments.e5_rescore results/e5_large results/e5_large_r2
    python -m csp.experiments.e5_rescore --profile --sizes 12,14,16
    python -m csp.experiments.e5_rescore --predict --sizes 12,14,16
"""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
import csv
import functools
import json
import pathlib
import random
import re
import statistics

from csp import problems
from csp import solver
from csp.experiments import e5_llm_order
from csp.experiments import e6_ordering_probe as e6

# Queens still to place, as the rows of the table by effort.
LEFT_ROWS = (
    ("11 or more", lambda left: left >= 11),
    ("10", lambda left: left == 10),
    ("9", lambda left: left == 9),
    ("8", lambda left: left == 8),
    ("7", lambda left: left == 7),
    ("6 or fewer", lambda left: left <= 6),
)

# Counts are exact below the cap. A count equal to the cap means "at least this
# many", which is all the buckets below need.
CAP = 101
BUCKETS = ((0, "0"), (5, "1-5"), (20, "6-20"), (100, "21-100"))
SMALL = 5

# Two accounts of when the model's first choice is right, both read off E6's
# medium-effort decisions that had a dead-end candidate (results/e6_probe.csv):
#   at most 5 solutions behind the decision: first choice alive 78 of 86
#   at most 8 queens still to place:         first choice alive 73 of 76
#   9 or more queens still to place:         12 of 19, where chance expects 10.9
# On boards up to n = 12 the two could not be told apart well, because small
# boards have few solutions and few queens left at once. They disagree on
# larger boards, which is what the larger E5 run tests.
P_SOLUTIONS = 78 / 86
P_REMAINING = 73 / 76
REMAINING_LIMIT = 8
ACCOUNTS = ("solutions", "remaining")

DECISION_FIELDS = [
    "instance",
    "n",
    "decision",
    "depth",
    "queens_left",
    "prefix",
    "n_candidates",
    "n_alive",
    "solutions_behind",
    "bucket",
    "effort",
    "asked_at_top",
    "fell_back",
    "model_first",
    "model_first_alive",
    "model_first_best",
    "concordance",
    "lcv_first",
    "lcv_first_alive",
    "model_picks_lcv",
    "static_first_alive",
    "dead_tried",
    "cost_backtracks",
    "cost_decisions",
    "repaired",
    "completion_tokens",
    "reasoning_tokens",
    "latency_s",
]

_ASSIGNED = re.compile(r"^Already assigned: (\{.*\})$", re.MULTILINE)
_INSTANCE = re.compile(r"nqueens(\d+)")


@functools.lru_cache(maxsize=None)
def count_capped(n: int, prefix: tuple[int, ...], cap: int = CAP) -> int:
    """Count placements extending a prefix on the ordinary board, up to a cap.

    The search stops once `cap` solutions are found, so a decision with
    millions of solutions behind it costs no more than one with a hundred.
    It always fills the column with the fewest open rows next. The count does
    not depend on that order, but the time does: taken left to right, the
    first solutions behind a short prefix on a board of 20 queens are tens of
    thousands of dead ends away. Written separately from the project solver
    and from E6's counter; `--self-check` compares all three.
    """
    columns = down = up = 0
    for column, row in enumerate(prefix):
        bit, a, b = 1 << row, 1 << (row + column), 1 << (row - column + n - 1)
        if columns & bit or down & a or up & b:
            return 0
        columns, down, up = columns | bit, down | a, up | b
    full = (1 << n) - 1
    found = 0

    def search(todo: tuple[int, ...], columns: int, down: int, up: int) -> None:
        nonlocal found
        if not todo:
            found += 1
            return
        # A column with no open row ends the branch, as forward checking
        # would; otherwise branch on the column with the fewest open rows.
        column, free, fewest = -1, 0, n + 1
        for other in todo:
            rows = full & ~(columns | (down >> other) | (up >> (n - 1 - other)))
            if not rows:
                return
            size = rows.bit_count()
            if size < fewest:
                column, free, fewest = other, rows, size
        rest = tuple(other for other in todo if other != column)
        while free and found < cap:
            bit = free & -free
            free ^= bit
            row = bit.bit_length() - 1
            search(
                rest,
                columns | bit,
                down | (1 << (row + column)),
                up | (1 << (row - column + n - 1)),
            )

    search(tuple(range(len(prefix), n)), columns, down, up)
    return found


@functools.lru_cache(maxsize=None)
def exhaust_cost(n: int, prefix: tuple[int, ...]) -> tuple[int, int]:
    """Price the proof that nothing lies behind a prefix.

    Returns the variable nodes forward checking opens below the prefix and,
    of those, the ones offering two or more values. Behind a dead end every
    opened node ends exhausted, so the first number is the backtracks the
    choice costs and the second the ordering decisions it puts to the model.
    Neither depends on the order values are tried in, because a dead end is
    searched to the bottom whatever the order.

    Raises:
        ValueError: A solution lies behind the prefix, so it has no such cost.
    """
    columns = down = up = 0
    for column, row in enumerate(prefix):
        bit, a, b = 1 << row, 1 << (row + column), 1 << (row - column + n - 1)
        if columns & bit or down & a or up & b:
            return 0, 0
        columns, down, up = columns | bit, down | a, up | b
    full = (1 << n) - 1
    nodes = choices = 0

    def wiped(column: int, columns: int, down: int, up: int) -> bool:
        """Whether some column from this one on has no open row left."""
        return any(
            not full & ~(columns | (down >> later) | (up >> (n - 1 - later)))
            for later in range(column, n)
        )

    def search(column: int, columns: int, down: int, up: int) -> None:
        nonlocal nodes, choices
        nodes += 1
        free = full & ~(columns | (down >> column) | (up >> (n - 1 - column)))
        if free & (free - 1):
            choices += 1
        while free:
            bit = free & -free
            free ^= bit
            row = bit.bit_length() - 1
            if column + 1 == n:
                raise ValueError(f"a solution lies behind {prefix} on n={n}")
            taken = columns | bit
            falling = down | (1 << (row + column))
            rising = up | (1 << (row - column + n - 1))
            if not wiped(column + 1, taken, falling, rising):
                search(column + 1, taken, falling, rising)

    if len(prefix) >= n:
        raise ValueError(f"{prefix} is a complete placement on n={n}")
    # A value whose placement empties a later column is refused by forward
    # checking before any node is opened: a wrong choice that costs nothing.
    if not wiped(len(prefix), columns, down, up):
        search(len(prefix), columns, down, up)
    return nodes, choices


def open_rows(
    n: int, prefix: Sequence[int], column: int | None = None
) -> tuple[int, ...]:
    """Rows forward checking leaves open for a column, by default the next."""
    column = len(prefix) if column is None else column
    return tuple(
        row
        for row in range(n)
        if all(
            row != placed_row and abs(row - placed_row) != column - placed
            for placed, placed_row in enumerate(prefix)
        )
    )


def lcv_order(
    n: int, prefix: Sequence[int], candidates: Sequence[int]
) -> tuple[int, ...]:
    """LCV's ordering here, ties to the smaller value as in the solver."""
    column = len(prefix)
    future = {
        other: open_rows(n, prefix, other) for other in range(column + 1, n)
    }

    def cost(value: int) -> int:
        return sum(
            1
            for other, rows in future.items()
            for row in rows
            if row == value or abs(row - value) == other - column
        )

    return tuple(sorted(candidates, key=lambda value: (cost(value), value)))


def lcv_first(n: int, prefix: Sequence[int], candidates: Sequence[int]) -> int:
    """LCV's first choice here."""
    return lcv_order(n, prefix, candidates)[0]


def forecast(
    n: int, horizon: int, noise: float = 0.0, free: int = 0, seed: int = 0
) -> tuple[int, int]:
    """Backtracks and decisions of a model that computes only near the bottom.

    The account under test: with more than `horizon` queens left the model
    answers with LCV's ordering, and with `horizon` or fewer left it puts a
    live value first. The search then backtracks only out of the dead ends
    that LCV's ordering enters above the horizon, and `exhaust_cost` prices
    each of them exactly. A horizon of 0 is LCV throughout.

    The model does not follow LCV's path from the first column, so two knobs
    move the search off it: above the horizon the first choice is a uniformly
    random candidate with probability `noise`, and always so in the first
    `free` columns. With both at 0 the result does not depend on `seed`.

    The account reads exact counts, so it is a statement to test and never a
    usable heuristic.
    """
    rng = random.Random(f"{n}-{horizon}-{noise}-{free}-{seed}")
    prefix: tuple[int, ...] = ()
    backtracks = decisions = 0
    while len(prefix) < n:
        candidates = open_rows(n, prefix)
        decisions += len(candidates) > 1
        if n - len(prefix) > horizon:
            order = list(lcv_order(n, prefix, candidates))
            if len(prefix) < free or (noise and rng.random() < noise):
                first = rng.choice(candidates)
                order.remove(first)
                order.insert(0, first)
        else:
            order = sorted(
                candidates,
                key=lambda row: (-count_capped(n, (*prefix, row)), row),
            )
        for value in order:
            if count_capped(n, (*prefix, value), 1):
                break
            cost = exhaust_cost(n, (*prefix, value))
            backtracks += cost[0]
            decisions += cost[1]
        else:
            raise ValueError(f"no live value after {prefix} on n={n}")
        prefix = (*prefix, value)
    return backtracks, decisions


def summarize_forecast(
    sizes: Sequence[int],
    horizons: Sequence[int],
    noise: float,
    free: int,
    runs: int,
) -> str:
    """Tabulate the forecast per board and horizon.

    Without noise there is one search per cell, shown as backtracks and
    decisions. With noise each cell is the share of `runs` searches that end
    at or below the median of 300 random orders, then the share with no
    backtrack.
    """
    exact = not noise and not free
    lines = [
        "the account: LCV's order with more than `horizon` queens left, a "
        "live value first with `horizon` or fewer",
    ]
    if exact:
        lines.append("each cell: backtracks (decisions)")
    else:
        lines += [
            f"above the horizon a random candidate goes first {noise:.0%} of "
            f"the time, and always in the first {free} columns",
            f"each cell: share of {runs} searches at or below the random "
            "median (share with no backtrack)",
        ]
    head = f"{'n':<5}" + ("" if exact else f"{'random median':>15}")
    lines.append(head + "".join(f"{'horizon ' + str(h):>18}" for h in horizons))
    for n in sizes:
        line = f"{n:<5}"
        if exact:
            cells = [forecast(n, horizon) for horizon in horizons]
            line += "".join(f"{f'{b} ({d})':>18}" for b, d in cells)
        else:
            model = problems.nqueens(n)
            median = statistics.median(
                solver.backtrack(
                    model, select="static", order="random", infer="fc", seed=s
                ).backtracks
                for s in range(300)
            )
            line += f"{median:>15g}"
            for horizon in horizons:
                counts = [
                    forecast(n, horizon, noise, free, seed)[0]
                    for seed in range(runs)
                ]
                within = sum(1 for value in counts if value <= median) / runs
                clean = sum(1 for value in counts if value == 0) / runs
                line += f"{f'{within:.2f} ({clean:.2f})':>18}"
        lines.append(line)
    return "\n".join(lines)


def bucket(total: int) -> str:
    """Name the range the number of solutions behind a decision falls in."""
    for limit, label in BUCKETS:
        if total <= limit:
            return label
    return ">100"


def score(
    n: int,
    prefix: Sequence[int],
    candidates: Sequence[int],
    order: Sequence[int] | None = None,
) -> dict[str, object]:
    """Describe one decision and, if an ordering is given, how good it was."""
    prefix = tuple(prefix)
    counts = {row: count_capped(n, (*prefix, row)) for row in candidates}
    alive = [row for row in candidates if counts[row] > 0]
    total = sum(counts.values())
    exact = all(value < CAP for value in counts.values())
    lcv = lcv_first(n, prefix, candidates)
    result: dict[str, object] = {
        "n": n,
        "depth": len(prefix),
        "queens_left": n - len(prefix),
        "prefix": json.dumps(list(prefix)),
        "n_candidates": len(candidates),
        "n_alive": len(alive),
        "solutions_behind": total if exact else f">={total}",
        "bucket": bucket(total),
        "lcv_first": lcv,
        "lcv_first_alive": counts[lcv] > 0,
        "static_first_alive": counts[candidates[0]] > 0,
    }
    if order:
        first = order[0]
        agreement = e6.concordance(order, counts) if exact else None
        # The dead ends the search enters here: every dead value placed
        # before the first live one. With no live value the node itself is
        # part of a dead end entered higher up, and is priced there.
        tried: list[int] = []
        if alive:
            for value in order:
                if counts[value] > 0:
                    break
                tried.append(value)
        costs = [exhaust_cost(n, (*prefix, value)) for value in tried]
        result.update(
            {
                "model_first": first,
                "model_first_alive": counts[first] > 0,
                "model_first_best": counts[first] == max(counts.values())
                if exact
                else "",
                "model_picks_lcv": first == lcv,
                "concordance": "" if agreement is None else round(agreement, 4),
                "dead_tried": json.dumps(tried) if alive else "",
                "cost_backtracks": sum(cost[0] for cost in costs),
                "cost_decisions": sum(cost[1] for cost in costs),
            }
        )
    return result


def logged_decisions(
    path: pathlib.Path, effort: str = ""
) -> list[dict[str, object]]:
    """Read one E5 raw log and score every N-Queens decision in it.

    The state is rebuilt from the log and then checked against the candidate
    list the solver actually showed the model, so a mismatch between this
    module's idea of forward checking and the solver's is an error, not a
    silently wrong score. `effort` labels decisions from logs written before
    the effort was recorded per decision.
    """
    rows: list[dict[str, object]] = []
    for index, line in enumerate(path.read_text(encoding="utf-8").splitlines()):
        if not line.strip():
            continue
        record = json.loads(line)
        match = _INSTANCE.fullmatch(str(record.get("instance", "")))
        if not match:
            continue
        n = int(match.group(1))
        assigned = record.get("assigned")
        if assigned is None:
            found = _ASSIGNED.search(record["prompt"])
            assigned = json.loads(found.group(1)) if found else {}
        prefix = tuple(
            assigned[f"Q{column}"] for column in range(len(assigned))
        )
        candidates = tuple(record["candidates"])
        if candidates != open_rows(n, prefix):
            raise SystemExit(
                f"{path}: decision {index} lists candidates {candidates} but "
                f"forward checking leaves {open_rows(n, prefix)} after {prefix}"
            )
        if record.get("spared"):
            # Not put to the model, because no candidate could reach a
            # solution. That claim is checked here and nothing is scored.
            if any(count_capped(n, (*prefix, row), 1) for row in candidates):
                raise SystemExit(
                    f"{path}: decision {index} was spared but a candidate "
                    f"after {prefix} can still reach a solution"
                )
            continue
        row = score(n, prefix, candidates, record.get("ordered"))
        # A decision that fell back was paid for twice: the reply that gave
        # no ordering and the one that was used.
        tokens = record.get("completion_tokens", "")
        if record.get("top_completion_tokens") is not None:
            tokens = (tokens or 0) + record["top_completion_tokens"]
        row.update(
            {
                "instance": record["instance"],
                "decision": record.get("decision", index),
                "effort": record.get("effort") or effort or "?",
                "asked_at_top": bool(record.get("asked_at_top")),
                "fell_back": bool(record.get("fell_back")),
                "repaired": record.get("repaired", ""),
                "completion_tokens": tokens,
                "reasoning_tokens": record.get("reasoning_tokens", ""),
                "latency_s": record.get("latency_s", ""),
                # Kept for the functions below; not columns of the CSV.
                "prompt": record["prompt"],
                "assigned": assigned,
                "candidates": list(candidates),
                "ordered": record.get("ordered"),
            }
        )
        rows.append(row)
    return rows


def _share(rows: Sequence[Mapping[str, object]], field: str) -> str:
    if not rows:
        return "-"
    hits = sum(1 for row in rows if row.get(field) is True)
    return f"{hits}/{len(rows)}"


def _chance(rows: Sequence[Mapping[str, object]]) -> str:
    if not rows:
        return "-"
    expected = sum(
        int(row["n_alive"]) / int(row["n_candidates"]) for row in rows
    )
    return f"{expected:.1f}/{len(rows)}"


def _risky(rows: Sequence[Mapping[str, object]]) -> list[Mapping[str, object]]:
    """Decisions that can be got right or wrong: some value alive, some not.

    A decision with no live value was doomed by an earlier choice and says
    nothing about this one.
    """
    return [
        row
        for row in rows
        if 0 < int(row["n_alive"]) < int(row["n_candidates"])
    ]


def _tokens(rows: Sequence[Mapping[str, object]]) -> str:
    values = [
        int(row["completion_tokens"])
        for row in rows
        if row.get("completion_tokens") not in (None, "")
    ]
    return f"{statistics.median(values):.0f}" if values else "-"


def _asked(row: Mapping[str, object]) -> str:
    """Name the effort that produced a decision's ordering."""
    return f"{row['effort']}*" if row.get("fell_back") else str(row["effort"])


def _line(label: str, group: Sequence[Mapping[str, object]]) -> str:
    risky = _risky(group)
    doomed = sum(1 for row in group if int(row["n_alive"]) == 0)
    return (
        f"{label:<24}{len(group):>10}{doomed:>8}{len(risky):>7}"
        f"{_share(risky, 'model_first_alive'):>10}{_chance(risky):>11}"
        f"{_share(risky, 'lcv_first_alive'):>8}"
        f"{_share(risky, 'static_first_alive'):>8}"
        f"{_share(risky, 'model_picks_lcv'):>10}{_tokens(risky):>9}"
    )


def summarize(rows: Sequence[Mapping[str, object]]) -> str:
    """Tabulate first-choice quality per run, instance and kind of decision."""
    head = (
        f"{'':<24}{'decisions':>10}{'doomed':>8}{'risky':>7}"
        f"{'model':>10}{'chance':>11}{'lcv':>8}{'static':>8}"
        f"{'= lcv':>10}{'tokens':>9}"
    )
    lines = [
        "first choice alive on risky decisions: model, chance, lcv, static",
        head,
        "-" * len(head),
    ]
    runs = list(dict.fromkeys(str(row.get("run", "")) for row in rows))
    for run in runs:
        mine = [row for row in rows if str(row.get("run", "")) == run]
        if len(runs) > 1 or run:
            lines.append(run)
        sizes = {str(row["instance"]): int(row["n"]) for row in mine}
        for key in sorted(sizes, key=sizes.get):
            group = [row for row in mine if row["instance"] == key]
            lines.append(_line(f"  {key}", group))
        if len(sizes) > 1:
            lines.append(_line("  all boards", mine))
    lines += ["", "by queens still to place and effort asked, all runs:"]
    for label, keep in LEFT_ROWS:
        group = [row for row in rows if keep(int(row["queens_left"]))]
        for effort in sorted({_asked(row) for row in group}):
            lines.append(
                _line(
                    f"  {label:<12}{effort}",
                    [row for row in group if _asked(row) == effort],
                )
            )
    lines += ["", "by solutions behind the decision, all runs:"]
    for _, label in (*BUCKETS, (None, ">100")):
        group = [row for row in rows if row["bucket"] == label]
        if group:
            lines.append(_line(f"  {label}", group))
    lines += [
        "",
        "risky  = some candidate can reach a solution and some cannot",
        "doomed = no candidate can: an earlier choice ended this branch",
        "chance = first choices expected alive under a uniformly random order",
        "= lcv  = risky decisions where the model's first choice is LCV's",
        "tokens = median output tokens of the risky decisions in the row",
    ]
    if any(row.get("fell_back") for row in rows):
        lines.append(
            "*      = the higher effort gave no ordering, so this one was asked"
        )
    return "\n".join(lines)


def _read_csv(path: pathlib.Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def run_labels(directories: Sequence[pathlib.Path]) -> list[str]:
    """Name each run by its directory, or by its full path if names clash."""
    names = [directory.name or str(directory) for directory in directories]
    if len(set(names)) == len(names):
        return names
    return [str(directory) for directory in directories]


def account(
    directory: pathlib.Path, rows: Sequence[Mapping[str, object]], label: str
) -> list[dict[str, object]]:
    """Explain each search of a run by the dead ends its first choices entered.

    For a search that finished, the dead ends must add up to the solver's
    backtracks; `explained` records whether they do. For one that was
    abandoned they give a lower bound on what finishing would have taken.
    """
    measured = _read_csv(directory / "e5.csv")
    sidecar = {
        row["instance"]: row for row in _read_csv(directory / "e5_orderer.csv")
    }
    result = []
    sizes = {str(row["instance"]): int(row["n"]) for row in rows}
    for key in sorted(sizes, key=sizes.get):
        mine = [row for row in rows if row["instance"] == key]
        # Decisions with a live value lie on the path to the solution; the
        # rest were met inside dead ends.
        path = [row for row in mine if int(row["n_alive"]) > 0]
        wrong = [row for row in path if row.get("model_first_alive") is False]
        backtracks = sum(int(row["cost_backtracks"]) for row in path)
        decisions = len(path) + sum(int(row["cost_decisions"]) for row in path)
        side = sidecar.get(key, {})
        solved = [
            int(row["backtracks"])
            for row in measured
            if row["instance"] == key and row["order"] == "llm"
        ]
        random_runs = [
            int(row["backtracks"])
            for row in measured
            if row["instance"] == key and row["order"] == "random"
        ]
        counted = int(side.get("backtracks_lower_bound") or 0)
        entry: dict[str, object] = {
            "run": label,
            "instance": key,
            "completed": bool(solved),
            "stop_reason": side.get("stop_reason", ""),
            "backtracks": solved[0] if solved else max(backtracks, counted),
            "counted": counted,
            "asked": int(side.get("decisions") or len(mine)),
            "decisions_needed": decisions,
            "wrong": wrong,
            "explained": backtracks == solved[0] if solved else None,
            "random": random_runs,
            "tokens": int(side.get("completion_tokens") or 0),
            "top_calls": int(side.get("top_calls") or 0),
            "top_fallbacks": int(side.get("top_fallbacks") or 0),
            "spared": int(side.get("spared") or 0),
        }
        if random_runs:
            entry["beaten_by"] = sum(
                1 for value in random_runs if value < int(entry["backtracks"])
            ) / len(random_runs)
        result.append(entry)
    return result


def summarize_account(accounts: Sequence[Mapping[str, object]]) -> str:
    """Tabulate what each wrong first choice cost and how each search ended."""
    wide = max([len(str(entry["run"])) for entry in accounts] + [3]) + 2
    lines = [
        "wrong first choices on the path to the solution, and their exact cost",
        f"{'run':<{wide}}{'board':<11}{'Q':<5}{'left':>5}{'effort':>9}"
        f"{'alive':>7}{'tried':>12}{'tokens':>8}{'backtracks':>12}"
        f"{'decisions':>11}",
        "-" * (wide + 80),
    ]
    for entry in accounts:
        for row in entry["wrong"]:
            tried = ",".join(str(v) for v in json.loads(str(row["dead_tried"])))
            lines.append(
                f"{str(entry['run']):<{wide}}{str(entry['instance']):<11}"
                f"{'Q' + str(row['depth']):<5}{row['queens_left']:>5}"
                f"{_asked(row):>9}"
                f"{str(row['n_alive']) + '/' + str(row['n_candidates']):>7}"
                f"{tried:>12}{str(row.get('completion_tokens') or '-'):>8}"
                f"{row['cost_backtracks']:>12}{row['cost_decisions']:>11}"
            )
    if len(lines) == 3:
        lines.append("(none)")
    lines += [
        "",
        "alive = live values among the candidates; tried = dead values placed "
        "before a live one",
        "backtracks, decisions = what searching those dead ends to the bottom "
        "takes, in any order",
        "",
        "how each search ended",
        f"{'run':<{wide}}{'board':<11}{'backtracks':>11}{'random better':>15}"
        f"{'asked':>7}{'spared':>8}{'needed':>8}{'tokens':>9}{'top':>5}"
        f"{'fell back':>11}{'  note'}",
        "-" * (wide + 94),
    ]
    unexplained = []
    for entry in accounts:
        done = bool(entry["completed"])
        value = f"{'' if done else '>='}{entry['backtracks']}"
        if "beaten_by" in entry:
            share = f"{'' if done else '>='}{entry['beaten_by']:.0%}"
        else:
            share = "-"
        note = ""
        if not done:
            note = (
                f"abandoned ({entry['stop_reason'] or 'no result'}) "
                f"after counting {entry['counted']}"
            )
        elif entry["explained"] is False:
            note = "NOT EXPLAINED by the dead ends above"
            unexplained.append(entry)
        lines.append(
            f"{str(entry['run']):<{wide}}{str(entry['instance']):<11}"
            f"{value:>11}"
            f"{share:>15}{entry['asked']:>7}{entry.get('spared', 0):>8}"
            f"{entry['decisions_needed']:>8}"
            f"{entry['tokens']:>9}{entry['top_calls']:>5}"
            f"{entry['top_fallbacks']:>11}  {note}"
        )
    finished = [entry for entry in accounts if entry["completed"]]
    add_up = [
        entry
        for entry in finished
        if int(entry["asked"]) + int(entry.get("spared", 0))
        == int(entry["decisions_needed"])
    ]
    lines += [
        "",
        "random better = share of the run's random-order searches that needed "
        "fewer backtracks",
        "asked  = ordering decisions put to the model; spared = decisions "
        "inside dead ends that were not put to it",
        "needed = decisions a search that asks everywhere takes to the end, "
        "given the dead ends entered",
        ">=     = abandoned: the dead ends already entered cost at least this",
        "tokens = output tokens of every reply the search used, replayed "
        "replies included",
        f"check: the dead ends account for every backtrack in "
        f"{len(finished) - len(unexplained)} of {len(finished)} finished "
        "searches",
        f"check: asked and spared add up to needed in {len(add_up)} of "
        f"{len(finished)} finished searches",
    ]
    return "\n".join(lines)


def midrank(value: int, sample: Sequence[int]) -> float:
    """Share of the sample below a value, counting ties as half."""
    below = sum(1 for other in sample if other < value)
    equal = sum(1 for other in sample if other == value)
    return (below + equal / 2) / len(sample)


def rank_test(
    accounts: Sequence[Mapping[str, object]], draws: int = 100_000
) -> tuple[float, float, int]:
    """Rank every finished search among the random orders of its board.

    Returns the mean rank, the share of draws in which searches that were
    one more random order each would reach a mean rank at least as high, and
    the number of searches. The draws use a fixed seed.
    """
    done = [e for e in accounts if e["completed"] and e.get("random")]
    if not done:
        return float("nan"), float("nan"), 0
    observed = sum(midrank(int(e["backtracks"]), e["random"]) for e in done)
    pools = [
        [midrank(value, e["random"]) for value in e["random"]] for e in done
    ]
    rng = random.Random(0)
    hits = sum(
        1
        for _ in range(draws)
        if sum(rng.choice(pool) for pool in pools) >= observed - 1e-9
    )
    return observed / len(done), hits / draws, len(done)


def summarize_boards(accounts: Sequence[Mapping[str, object]]) -> str:
    """Put the searches of each board together, over every run listed."""
    boards: dict[str, list[Mapping[str, object]]] = {}
    for entry in accounts:
        boards.setdefault(str(entry["instance"]), []).append(entry)
    lines = [
        "searches of the same board, over every run listed",
        f"{'board':<11}{'searches':>9}{'open':>6}{'none':>6}{'median':>8}"
        f"{'least':>7}{'most':>7}{'random median':>15}"
        f"{'at or below it':>16}{'mean rank':>11}",
        "-" * 96,
    ]
    for key in sorted(boards, key=lambda name: int(name[7:])):
        done = [e for e in boards[key] if e["completed"]]
        still = len(boards[key]) - len(done)
        if not done:
            lines.append(f"{key:<11}{0:>9}{still:>6}")
            continue
        values = sorted(int(e["backtracks"]) for e in done)
        sample = done[0]["random"]
        middle = statistics.median(sample) if sample else float("nan")
        ranks = [midrank(value, sample) for value in values] if sample else []
        lines.append(
            f"{key:<11}{len(done):>9}{still:>6}"
            f"{sum(1 for value in values if value == 0):>6}"
            f"{statistics.median(values):>8g}{values[0]:>7}{values[-1]:>7}"
            f"{middle:>15g}"
            f"{sum(1 for value in values if value <= middle):>16}"
            + (f"{sum(ranks) / len(ranks):>11.2f}" if ranks else "")
        )
    mean, share, count = rank_test(accounts)
    lines += [
        "",
        "open = abandoned searches, left out of the other columns; none = "
        "searches with no backtrack",
        "mean rank = share of the board's random orders that needed fewer "
        "backtracks, ties counted as half",
    ]
    if count:
        lines.append(
            f"all {count} finished searches: mean rank {mean:.3f}; searches "
            "that were one more random order each reach a mean rank this "
            f"high in {share:.2%} of 100000 draws"
        )
    return "\n".join(lines)


def load(
    directories: Sequence[pathlib.Path],
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """Score every listed run without writing anything.

    Returns the scored decisions of all runs and one account per search.
    """
    everything: list[dict[str, object]] = []
    accounts: list[dict[str, object]] = []
    labels = run_labels(directories)
    for directory, label in zip(directories, labels, strict=True):
        path = directory / "e5_raw.jsonl"
        if not path.exists():
            raise SystemExit(f"{path} does not exist")
        metadata = {}
        if (directory / "e5_metadata.json").exists():
            metadata = json.loads(
                (directory / "e5_metadata.json").read_text(encoding="utf-8")
            )
        rows = logged_decisions(path, str(metadata.get("effort") or ""))
        for row in rows:
            row["run"] = label
            row["directory"] = str(directory)
        everything.extend(rows)
        accounts.extend(account(directory, rows, label))
    return everything, accounts


def rescore(
    directories: Sequence[pathlib.Path],
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """Score every listed run and write e5_decisions.csv beside each raw log."""
    rows, accounts = load(directories)
    for directory in directories:
        with (directory / "e5_decisions.csv").open(
            "w", encoding="utf-8", newline=""
        ) as handle:
            writer = csv.DictWriter(
                handle, fieldnames=DECISION_FIELDS, extrasaction="ignore"
            )
            writer.writeheader()
            writer.writerows(
                row for row in rows if row["directory"] == str(directory)
            )
    return rows, accounts


def risky_positions(
    directories: Sequence[pathlib.Path], band: tuple[int, int]
) -> list[dict[str, object]]:
    """Collect the distinct risky decisions earlier searches met in a band.

    A position is one board state on the path to a solution where some value
    is alive and some is dead, with a number of queens still to place inside
    the band (an upper end of 0 means none). Each comes with the prompt the
    search sent and with what every earlier ask of it answered.
    """
    low, high = band
    found: dict[tuple[str, str], dict[str, object]] = {}
    rows, _ = load(directories)
    for row in _risky(rows):
        left = int(row["queens_left"])
        if left < low or (high and left > high):
            continue
        position = found.setdefault(
            (str(row["instance"]), str(row["prefix"])),
            {
                key: row[key]
                for key in (
                    "instance",
                    "n",
                    "depth",
                    "queens_left",
                    "prefix",
                    "n_candidates",
                    "n_alive",
                    "solutions_behind",
                    "lcv_first",
                    "lcv_first_alive",
                    "prompt",
                    "assigned",
                    "candidates",
                )
            }
            | {"earlier": []},
        )
        position["earlier"].append(
            {
                key: row.get(key)
                for key in (
                    "run",
                    "effort",
                    "model_first",
                    "model_first_alive",
                    "model_picks_lcv",
                    "completion_tokens",
                )
            }
        )
    return sorted(
        found.values(),
        key=lambda item: (int(item["n"]), int(item["depth"]), item["prefix"]),
    )


def summarize_positions(
    positions: Sequence[Mapping[str, object]],
    answers: Sequence[Mapping[str, object]],
    label: str,
) -> str:
    """Set new answers to earlier searches' risky decisions beside the old.

    `answers` holds one scored decision per position, in the same order, or
    an entry without `model_first` where the model returned no ordering.
    """

    def verdict(first: object, alive: object) -> str:
        return f"{first} {'alive' if alive else 'DEAD'}"

    lines = [
        f"{'board':<11}{'Q':<5}{'left':>5}{'alive':>7}{'lcv':>10}"
        f"  {'earlier asks':<34}{label + ' now':<12}{'tokens':>8}",
        "-" * 94,
    ]
    for position, answer in zip(positions, answers, strict=True):
        earlier = ", ".join(
            verdict(ask["model_first"], ask["model_first_alive"])
            for ask in position["earlier"]
        )
        if "model_first" in answer:
            now = verdict(answer["model_first"], answer["model_first_alive"])
        else:
            now = "no ordering"
        ratio = f"{position['n_alive']}/{position['n_candidates']}"
        lines.append(
            f"{str(position['instance']):<11}{'Q' + str(position['depth']):<5}"
            f"{position['queens_left']:>5}"
            f"{ratio:>7}"
            f"{verdict(position['lcv_first'], position['lcv_first_alive']):>10}"
            f"  {earlier:<34}{now:<12}"
            f"{str(answer.get('completion_tokens') or '-'):>8}"
        )
    asks = [ask for position in positions for ask in position["earlier"]]
    pairs = list(zip(positions, answers, strict=True))
    answered = [pair for pair in pairs if "model_first" in pair[1]]

    def alive(group: Sequence[tuple]) -> int:
        return sum(1 for _, answer in group if answer.get("model_first_alive"))

    def split(label_text: str, group: Sequence[tuple]) -> str:
        got = [pair for pair in group if "model_first" in pair[1]]
        return (
            f"{label_text} ({len(group)} positions): {len(got)} answered, "
            f"{label} now alive {alive(got)}"
        )

    was_wrong = [
        pair
        for pair in pairs
        if any(not ask["model_first_alive"] for ask in pair[0]["earlier"])
    ]
    was_right = [
        pair
        for pair in pairs
        if all(ask["model_first_alive"] for ask in pair[0]["earlier"])
    ]
    chance = sum(
        int(position["n_alive"]) / int(position["n_candidates"])
        for position in positions
    )
    spent = sum(int(answer.get("completion_tokens") or 0) for answer in answers)
    lines += [
        "",
        f"positions: {len(positions)}   answered: {len(answered)}   "
        f"no ordering: {len(positions) - len(answered)}",
        "first choice alive",
        f"  earlier asks              "
        f"{sum(1 for ask in asks if ask['model_first_alive'])}/{len(asks)}",
        f"  {label + ' now':<26}{alive(answered)}/{len(answered)}",
        f"  lcv                       "
        f"{sum(1 for p in positions if p['lcv_first_alive'])}/{len(positions)}",
        f"  chance                    {chance:.1f}/{len(positions)}",
        split("where an earlier ask chose a dead end", was_wrong),
        split("where every earlier ask chose a live value", was_right),
        "first choice is lcv's value",
        f"  earlier asks              "
        f"{sum(1 for ask in asks if ask['model_picks_lcv'])}/{len(asks)}",
        f"  {label + ' now':<26}"
        f"{sum(1 for _, a in answered if a['model_picks_lcv'])}"
        f"/{len(answered)}",
        f"output tokens: {spent} in all",
    ]
    for left in sorted(
        {int(p["queens_left"]) for p in positions}, reverse=True
    ):
        group = [pair for pair in pairs if int(pair[0]["queens_left"]) == left]
        got = [pair for pair in group if "model_first" in pair[1]]
        lines.append(
            f"  {left:>2} queens left: {len(group)} asked, {len(got)} "
            f"answered, alive {alive(got)}/{len(got)}, median tokens "
            f"{_tokens([answer for _, answer in group])}"
        )
    return "\n".join(lines)


def profile(n: int, paths: int, seed: int = 0) -> list[dict[str, object]]:
    """Describe the decisions met along random live paths, with no model call.

    Each path takes a uniformly random live value at every step, which is what
    a perfect first choice with arbitrary tie-breaking looks like.
    """
    rng = random.Random(1009 * n + seed)
    rows: list[dict[str, object]] = []
    for path in range(paths):
        prefix: list[int] = []
        for _ in range(n):
            candidates = open_rows(n, prefix)
            row = score(n, prefix, candidates)
            row["path"] = path
            rows.append(row)
            live = [
                value
                for value in candidates
                if count_capped(n, (*prefix, value)) > 0
            ]
            prefix.append(rng.choice(live))
    return rows


def summarize_profile(
    n: int, rows: Sequence[Mapping[str, object]], paths: int
) -> str:
    """Tabulate a profile by depth and total the dead ends a path walks past."""
    lines = [
        f"n = {n}, {paths} random live paths",
        f"{'depth':<7}{'to place':>9}{'candidates':>12}{'alive':>8}"
        f"{'risky':>8}{'small':>8}",
        "-" * 52,
    ]

    def risky_of(
        group: Sequence[Mapping[str, object]],
    ) -> list[Mapping[str, object]]:
        return [row for row in group if row["n_alive"] < row["n_candidates"]]

    for depth in range(n):
        group = [row for row in rows if row["depth"] == depth]
        risky = risky_of(group)
        small = [row for row in risky if row["bucket"] == "1-5"]
        lines.append(
            f"{depth:<7}{n - depth:>9}"
            f"{statistics.mean(r['n_candidates'] for r in group):>12.1f}"
            f"{statistics.mean(r['n_alive'] for r in group):>8.1f}"
            f"{len(risky) / len(group):>8.2f}"
            f"{(f'{len(small) / len(risky):.2f}' if risky else '-'):>8}"
        )
    risky = risky_of(rows)
    small = [row for row in risky if row["bucket"] == "1-5"]
    far = [row for row in risky if n - int(row["depth"]) > REMAINING_LIMIT]

    def dead(group: Sequence[Mapping[str, object]]) -> float:
        return (
            sum(1 - row["n_alive"] / row["n_candidates"] for row in group)
            / paths
        )

    lines += [
        "",
        f"risky decisions per path: {len(risky) / paths:.2f}",
        f"  with at most {SMALL} solutions behind them: "
        f"{len(small) / max(len(risky), 1):.0%}",
        f"  with more than {REMAINING_LIMIT} queens still to place: "
        f"{len(far) / max(len(risky), 1):.0%}",
        f"dead first choices per path under random ordering: {dead(rows):.2f}",
        f"  of which with more than {REMAINING_LIMIT} queens still to place: "
        f"{dead(far):.2f}",
        "",
        "risky = share of decisions at this depth with a dead-end candidate",
        f"small = share of those risky decisions with at most {SMALL} "
        "solutions behind them",
    ]
    return "\n".join(lines)


class RegimeOrderer:
    """A stand-in for the model that is right only where an account says so.

    On a decision with a dead-end candidate, the account decides whether the
    model is competent there. If it is, the first value is alive with the rate
    E6 measured; if not, the order is uniformly random. The class reads exact
    counts, so it is an account of behaviour to test, never a usable heuristic.
    """

    def __init__(self, n: int, seed: int, account: str) -> None:
        if account not in ACCOUNTS:
            raise ValueError(f"unknown account {account!r}")
        self.n = n
        self.rng = random.Random(seed)
        self.account = account

    def __call__(self, var, assignment, domains, candidates) -> tuple:
        """Return a permutation of the candidates under the chosen account."""
        del var, domains
        prefix = tuple(
            assignment[f"Q{column}"] for column in range(len(assignment))
        )
        order = list(candidates)
        self.rng.shuffle(order)
        counts = {
            row: count_capped(self.n, (*prefix, row), SMALL + 1)
            for row in order
        }
        alive = [row for row in order if counts[row] > 0]
        dead = [row for row in order if counts[row] == 0]
        if not alive or not dead:
            return tuple(order)
        if self.account == "solutions":
            competent = sum(counts.values()) <= SMALL
            rate = P_SOLUTIONS
        else:
            competent = self.n - len(prefix) <= REMAINING_LIMIT
            rate = P_REMAINING
        if competent:
            first = (alive if self.rng.random() < rate else dead)[0]
            order.remove(first)
            order.insert(0, first)
        return tuple(order)


def predict(n: int, runs: int) -> dict[str, list[int]]:
    """Backtracks under random ordering and under each account of the model."""
    model = problems.nqueens(n)
    result: dict[str, list[int]] = {"random": []}
    for seed in range(runs):
        stats = solver.backtrack(
            model, select="static", order="random", infer="fc", seed=seed
        )
        result["random"].append(stats.backtracks)
    for account in ACCOUNTS:
        result[account] = [
            solver.backtrack(
                model,
                select="static",
                order="static",
                infer="fc",
                value_orderer=RegimeOrderer(n, seed, account),
            ).backtracks
            for seed in range(runs)
        ]
    return result


def _spread(values: Sequence[int]) -> str:
    quartiles = statistics.quantiles(values, n=4)
    zero = sum(1 for value in values if value == 0) / len(values)
    return (
        f"median {statistics.median(values):g}  "
        f"IQR [{quartiles[0]:g}, {quartiles[2]:g}]"
        f"  zero backtracks in {zero:.0%} of runs"
    )


def self_check() -> None:
    """Compare this module's counter and candidate rule with other ones."""
    for n, expected in e6.KNOWN_TOTALS.items():
        if n > 10:
            continue
        found = count_capped(n, (), 10**9)
        status = "ok" if found == expected else "MISMATCH"
        print(f"  n={n:<3} counted {found:<5} published {expected:<5} {status}")
        if found != expected:
            raise SystemExit("capped counter disagrees with OEIS A000170")
    rng = random.Random(0)
    for n in (8, 10, 12):
        board = e6.standard_board(n)
        checked = 0
        while checked < 40:
            prefix = tuple(rng.randrange(n) for _ in range(rng.randrange(1, 5)))
            mine = count_capped(n, prefix, 10**9)
            if not _consistent(prefix):
                if mine:
                    raise SystemExit(
                        f"counted solutions behind a conflict: {prefix}"
                    )
                continue
            if mine != e6.count_completions(n, board.allowed, prefix):
                raise SystemExit(f"counters disagree on n={n} prefix={prefix}")
            checked += 1
    print(
        "  capped counter agrees with E6's counter on 120 consistent prefixes"
    )

    def watch(n: int):
        def callback(var, assignment, domains, candidates):
            del var, domains
            prefix = tuple(assignment[f"Q{c}"] for c in range(len(assignment)))
            if tuple(candidates) != open_rows(n, prefix):
                raise SystemExit(
                    f"candidate rule disagrees with the solver at {prefix}"
                )
            return tuple(candidates)

        return callback

    for n in (8, 10, 12):
        solver.backtrack(
            problems.nqueens(n),
            select="static",
            order="static",
            infer="fc",
            value_orderer=watch(n),
        )
    print("  candidate rule agrees with the project solver's forward checking")
    checked = _check_costs()
    print(
        f"  dead-end cost agrees with the project solver on {checked} dead ends"
    )
    for n in (8, 10, 12, 13):
        for horizon in (0, 5, 7, 9):
            follow = _Horizon(n, horizon)
            stats = solver.backtrack(
                problems.nqueens(n),
                select="static",
                order="static",
                infer="fc",
                value_orderer=follow,
            )
            if (stats.backtracks, follow.decisions) != forecast(n, horizon):
                raise SystemExit(
                    f"forecast disagrees with the solver at n={n}, "
                    f"horizon={horizon}"
                )
        lcv = solver.backtrack(
            problems.nqueens(n), select="static", order="lcv", infer="fc"
        )
        if lcv.backtracks != forecast(n, 0)[0]:
            raise SystemExit(f"horizon 0 is not the solver's LCV at n={n}")
    print("  forecast agrees with the project solver on 16 searches")
    compared, dead = _check_spare_rule()
    print(
        f"  E5's rule for sparing a decision agrees with the capped counter "
        f"on {compared} candidates, {dead} of them dead ends"
    )
    print("ground truth validated")


class _Horizon:
    """The account `forecast` prices, run as a callback of the solver."""

    def __init__(self, n: int, horizon: int) -> None:
        self.n = n
        self.horizon = horizon
        self.decisions = 0

    def __call__(self, var, assignment, domains, candidates) -> tuple:
        """Return LCV's ordering above the horizon, live values first below."""
        del var, domains
        prefix = tuple(assignment[f"Q{c}"] for c in range(len(assignment)))
        self.decisions += len(candidates) > 1
        if self.n - len(prefix) > self.horizon:
            return lcv_order(self.n, prefix, candidates)
        return tuple(
            sorted(
                candidates,
                key=lambda row: (-count_capped(self.n, (*prefix, row)), row),
            )
        )


class _Left(Exception):
    """Raised by `_Follow` once the search has left the prefix it follows."""


class _Follow:
    """Steer the project solver down one prefix and count what lies below."""

    def __init__(self, prefix: Sequence[int]) -> None:
        self.prefix = tuple(prefix)
        self.nodes = 0
        self.choices = 0

    def __call__(self, var, assignment, domains, candidates) -> tuple:
        """Put the prefix value first, then count nodes below the prefix."""
        del var, domains
        depth = len(assignment)
        placed = tuple(assignment[f"Q{column}"] for column in range(depth))
        if placed[: len(self.prefix)] != self.prefix[:depth]:
            raise _Left
        if depth < len(self.prefix):
            want = self.prefix[depth]
            return (want, *(value for value in candidates if value != want))
        self.nodes += 1
        self.choices += len(candidates) > 1
        return tuple(candidates)


def _check_costs() -> int:
    """Compare `exhaust_cost` with the project solver on sampled dead ends."""
    rng = random.Random(1)
    checked = 0
    for n in (8, 10, 12):
        found = 0
        while found < 25:
            prefix: list[int] = []
            for _ in range(rng.randrange(1, n - 3)):
                rows = open_rows(n, prefix)
                if not rows:
                    break
                prefix.append(rng.choice(rows))
            if not prefix or count_capped(n, tuple(prefix), 1):
                continue
            # The solver only opens the last value's node if every earlier
            # step survives forward checking, so sample reachable dead ends.
            if any(
                not open_rows(n, prefix[:cut], later)
                for cut in range(1, len(prefix))
                for later in range(cut, n)
            ):
                continue
            follow = _Follow(prefix)
            try:
                solver.backtrack(
                    problems.nqueens(n),
                    select="static",
                    order="static",
                    infer="fc",
                    value_orderer=follow,
                )
            except _Left:
                pass
            if (follow.nodes, follow.choices) != exhaust_cost(n, tuple(prefix)):
                raise SystemExit(
                    f"dead-end cost disagrees with the solver at {prefix}: "
                    f"{exhaust_cost(n, tuple(prefix))} against "
                    f"{(follow.nodes, follow.choices)}"
                )
            found += 1
            checked += 1
    return checked


def _check_spare_rule() -> tuple[int, int]:
    """Compare the rule E5 uses to spare a decision with the capped counter.

    Returns the candidates compared and how many of them were dead ends.
    """
    rng = random.Random(2)
    compared = dead = 0
    for n in (8, 10, 12, 14):
        model = problems.nqueens(n)
        whole = {name: frozenset(range(n)) for name in model.variables}
        for _ in range(60):
            prefix: list[int] = []
            for _ in range(rng.randrange(n - 4)):
                rows = open_rows(n, prefix)
                if not rows:
                    break
                prefix.append(rng.choice(rows))
            assignment = {f"Q{c}": row for c, row in enumerate(prefix)}
            for row in open_rows(n, prefix):
                mine = bool(count_capped(n, (*prefix, row), 1))
                theirs = e5_llm_order.reaches_solution(
                    model, assignment, whole, f"Q{len(prefix)}", row
                )
                if mine != theirs:
                    raise SystemExit(
                        f"spare rule disagrees with the counter at n={n}, "
                        f"prefix={prefix}, row={row}"
                    )
                compared += 1
                dead += not mine
    return compared, dead


def _consistent(prefix: Sequence[int]) -> bool:
    return all(
        prefix[i] != prefix[j] and abs(prefix[i] - prefix[j]) != j - i
        for i in range(len(prefix))
        for j in range(i + 1, len(prefix))
    )


def main() -> None:
    """Rescore logged runs, or profile and predict with no model call."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directories", nargs="*", type=pathlib.Path)
    parser.add_argument("--sizes", default="12,14,16")
    parser.add_argument("--paths", type=int, default=200)
    parser.add_argument("--runs", type=int, default=200)
    parser.add_argument("--profile", action="store_true")
    parser.add_argument("--predict", action="store_true")
    parser.add_argument("--forecast", action="store_true")
    parser.add_argument(
        "--horizons",
        default="0,7,9",
        help="Queens left up to which the model is taken to compute.",
    )
    parser.add_argument(
        "--noise",
        type=float,
        default=0.0,
        help="With --forecast: how often a random candidate goes first.",
    )
    parser.add_argument(
        "--free",
        type=int,
        default=0,
        help="With --forecast: first columns filled uniformly at random.",
    )
    parser.add_argument("--self-check", action="store_true")
    args = parser.parse_args()
    sizes = [int(part) for part in args.sizes.split(",") if part]
    if args.self_check:
        self_check()
        return
    if args.profile:
        for n in sizes:
            print(summarize_profile(n, profile(n, args.paths), args.paths))
            print()
        return
    if args.predict:
        labels = {
            "random": "random ordering",
            "solutions": f"right when <= {SMALL} solutions remain",
            "remaining": f"right when <= {REMAINING_LIMIT} queens remain",
        }
        for n in sizes:
            outcome = predict(n, args.runs)
            print(f"n = {n}, {args.runs} runs, backtracks")
            for key, label in labels.items():
                print(f"  {label:<34}{_spread(outcome[key])}")
        return
    if args.forecast:
        horizons = [int(part) for part in args.horizons.split(",") if part]
        print(
            summarize_forecast(
                sizes, horizons, args.noise, args.free, args.runs
            )
        )
        return
    if not args.directories:
        parser.error(
            "name at least one results directory, or use --profile, "
            "--predict or --forecast"
        )
    rows, accounts = rescore(args.directories)
    print(summarize(rows))
    print()
    print(summarize_account(accounts))
    boards = [str(entry["instance"]) for entry in accounts]
    if len(set(boards)) < len(boards):
        print()
        print(summarize_boards(accounts))
    print(
        f"\n{len(rows)} decisions scored -> "
        "e5_decisions.csv beside each raw log"
    )


if __name__ == "__main__":
    main()
