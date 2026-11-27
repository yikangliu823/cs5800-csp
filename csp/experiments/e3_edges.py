"""Run E3: three edge cases where inference stops and search must begin.

1. Triangle with two colors. AC-3 alone deletes no value, yet no coloring
   exists: arc consistency is not satisfiability.
2. K4 with three colors. Unsatisfiable and fully symmetric: every variable
   order, value order and inference level is compared.
3. Australia with Tasmania declared first or last. An unconstrained variable
   placed above a subtree that must be exhausted repeats it once per value.

Every solver and AC-3 result is judged by the independent checker, which
enumerates each instance exhaustively, before any number is reported.
"""

import argparse
from collections.abc import Iterator, Mapping
import csv
import dataclasses
import datetime
import hashlib
import itertools
import json
import pathlib
import platform
from typing import Any

from csp import checker
from csp import csp
from csp import problems
from csp import solver

CSV_FIELDS = [
    "instance",
    "n",
    "select",
    "order",
    "infer",
    "seed",
    "solved",
    "backtracks",
    "assignments",
    "constraint_checks",
    "values_pruned",
    "seconds",
]
STATUS_FIELDS = [
    "instance",
    "select",
    "order",
    "infer",
    "seed",
    "case",
    "count_all",
    "status",
    "complete",
    "solution_count",
    "reference_count",
    "verified",
]
AC3_FIELDS = [
    "instance",
    "n",
    "domain_values",
    "values_pruned",
    "constraint_checks",
    "arc_consistent",
    "reference_count",
    "verified",
]
SEED = 0
_SELECTIONS = ("static", "mrv", "mrv+degree")
_ORDERS = ("static", "lcv")
_INFERENCES = ("none", "fc", "mac")
_MEASURED = CSV_FIELDS[6:]
_COUNTERS = ("backtracks", "assignments", "constraint_checks", "values_pruned")
# CSV name, number of colors, enumerate all solutions, description.
_TASMANIA = (
    ("australia", 3, False, "3 colors, stop at the first solution"),
    ("australia_all", 3, True, "3 colors, enumerate all 18 solutions"),
    ("australia2", 2, False, "2 colors, no solution exists"),
)
_SOURCES = (
    "csp/csp.py",
    "csp/solver.py",
    "csp/problems.py",
    "csp/checker.py",
    "csp/experiments/e3_edges.py",
)
_PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]

# Chart ink and a two-hue categorical pair checked for color-vision
# deficiencies; text never takes a series color.
_INK = "#191919"
_MUTED = "#666666"
_GRID = "#e7e7e7"
_AXIS = "#c2c2c2"
_BLUE = "#257de0"
_ORANGE = "#f47230"
_CONFLICT = "#dc3c3d"


@dataclasses.dataclass(frozen=True)
class Trial:
    """One solver run belonging to an edge case.

    Attributes:
        case: One of triangle, k4 or tasmania.
        instance: CSV name, unique per model and search mode.
        model: Instance to solve.
        config: Solver keywords select, order and infer.
        count_all: Enumerate every solution instead of stopping at the first.
    """

    case: str
    instance: str
    model: csp.CSP
    config: Mapping[str, str]
    count_all: bool = False


def australia(colors: int, tasmania_first: bool) -> csp.CSP:
    """Recolor the Australia map and declare Tasmania first or last."""
    base = problems.australia()
    mainland = [name for name in base.variables if name != "T"]
    names = ["T", *mainland] if tasmania_first else [*mainland, "T"]
    return csp.CSP(
        names,
        {name: set(range(colors)) for name in names},
        base.neighbors,
        base.constraint,
        {"family": "coloring", "colors": colors},
    )


def trials() -> Iterator[Trial]:
    """Yield the 78 runs: 6 triangle, 18 K4 and 54 Tasmania-order runs."""
    for config in solver.CONFIGS.values():
        yield Trial("triangle", "triangle2", problems.triangle2(), config)
    for select, order, infer in itertools.product(
        _SELECTIONS, _ORDERS, _INFERENCES
    ):
        config = {"select": select, "order": order, "infer": infer}
        yield Trial("k4", "k4", problems.k4_3color(), config)
    for name, colors, count_all, _ in _TASMANIA:
        for position in ("first", "last"):
            model = australia(colors, position == "first")
            for select, infer in itertools.product(_SELECTIONS, _INFERENCES):
                config = {"select": select, "order": "static", "infer": infer}
                instance = f"{name}_T_{position}"
                yield Trial("tasmania", instance, model, config, count_all)


def ac3_instances() -> Iterator[tuple[str, csp.CSP]]:
    """Yield each distinct E3 model for propagation without search."""
    yield "triangle2", problems.triangle2()
    yield "k4", problems.k4_3color()
    yield "australia", australia(3, False)
    yield "australia2", australia(2, False)


def judge(
    model: csp.CSP, result: solver.Stats, count_all: bool, reference: int
) -> bool:
    """Compare a solver result with the independent checker's verdicts.

    Args:
        model: Instance that was solved.
        result: Outcome reported by the solver.
        count_all: Whether the solver was asked to enumerate every solution.
        reference: Number of solutions found by exhaustive enumeration.

    Returns:
        Whether the search finished, agreed on satisfiability in both of its
        verdict fields, returned only a solution the checker accepts, and
        counted exactly the solutions it was required to find.
    """
    status = "solved" if reference else "unsatisfiable"
    if not result.complete or result.status != status:
        return False
    if result.solved != (reference > 0):
        return False
    if result.solved and not checker.verify(model, result.solution):
        return False
    expected = reference if count_all or reference == 0 else 1
    return result.solution_count == expected


def judge_ac3(
    model: csp.CSP, closure: solver.AC3Result, solutions: list[dict]
) -> bool:
    """Compare standalone AC-3 with the definition of arc consistency.

    Args:
        model: Instance that was propagated.
        closure: Domains, wipeout flag and deletion count reported by AC-3.
        solutions: Every solution of the model, from exhaustive enumeration.

    Returns:
        Whether the remaining domains are subsets of the initial ones, the
        reported deletions equal the values actually missing, no value used
        by a solution was deleted, and the outcome matches the checker's own
        fixpoint: equal domains without a wipeout, or a wipeout that the
        fixpoint has too.
    """
    names = model.variables
    remaining = closure.domains
    if set(remaining) != set(names):
        return False
    if any(not remaining[name] <= model.domains[name] for name in names):
        return False
    missing = sum(len(model.domains[v]) - len(remaining[v]) for v in names)
    fixpoint = checker.arc_closure(model)
    wipeout = not all(fixpoint.values())
    if closure.values_pruned != missing or closure.consistent == wipeout:
        return False
    if closure.consistent != all(remaining.values()):
        return False
    if any(
        solution[v] not in remaining[v] for solution in solutions for v in names
    ):
        return False
    if wipeout:
        return all(fixpoint[name] <= remaining[name] for name in names)
    return remaining == fixpoint


def _write(
    path: pathlib.Path, fields: list[str], rows: list[dict[str, Any]]
) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _read(path: pathlib.Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def run(output: str | pathlib.Path) -> bool:
    """Run every trial, judge it independently and write the E3 records.

    Args:
        output: Results directory. Existing E3 files are replaced.

    Returns:
        Whether the checker confirmed every solver and AC-3 result.
    """
    output = pathlib.Path(output)
    output.mkdir(parents=True, exist_ok=True)
    started = datetime.datetime.now(datetime.UTC).isoformat()
    rows = []
    states = []
    references: dict[str, int] = {}
    for trial in trials():
        if trial.instance not in references:
            references[trial.instance] = checker.brute_force_count(trial.model)
        reference = references[trial.instance]
        result = solver.backtrack(
            trial.model, count_all=trial.count_all, seed=SEED, **trial.config
        )
        key = {"instance": trial.instance, **trial.config, "seed": SEED}
        rows.append(
            {
                **key,
                "n": len(trial.model.variables),
                **{field: getattr(result, field) for field in _MEASURED},
            }
        )
        states.append(
            {
                **key,
                "case": trial.case,
                "count_all": trial.count_all,
                "status": result.status,
                "complete": result.complete,
                "solution_count": result.solution_count,
                "reference_count": reference,
                "verified": judge(
                    trial.model, result, trial.count_all, reference
                ),
            }
        )
    closures = []
    for name, model in ac3_instances():
        closure = solver.ac3(model)
        solutions = list(checker.brute_force_solutions(model))
        closures.append(
            {
                "instance": name,
                "n": len(model.variables),
                "domain_values": sum(map(len, model.domains.values())),
                "values_pruned": closure.values_pruned,
                "constraint_checks": closure.constraint_checks,
                "arc_consistent": closure.consistent,
                "reference_count": len(solutions),
                "verified": judge_ac3(model, closure, solutions),
            }
        )
    _write(output / "e3_edges.csv", CSV_FIELDS, rows)
    _write(output / "e3_status.csv", STATUS_FIELDS, states)
    _write(output / "e3_ac3.csv", AC3_FIELDS, closures)
    metadata = {
        "started_utc": started,
        "finished_utc": datetime.datetime.now(datetime.UTC).isoformat(),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "seed": SEED,
        "source_sha256": {
            name: hashlib.sha256(
                (_PROJECT_ROOT / name).read_bytes()
            ).hexdigest()
            for name in _SOURCES
        },
    }
    (output / "e3_metadata.json").write_text(
        json.dumps(metadata, indent=2) + "\n", encoding="utf-8"
    )
    return all(record["verified"] for record in states + closures)


def _span(values: list[int]) -> str:
    """Format one number when all values agree, otherwise their range."""
    low, high = min(values), max(values)
    return str(low) if low == high else f"{low} to {high}"


def _table(header: list[str], body: list[list[object]]) -> list[str]:
    rule = ["---", *["---:"] * (len(header) - 1)]
    return [
        *("| " + " | ".join(map(str, row)) + " |" for row in (header, rule)),
        *("| " + " | ".join(map(str, row)) + " |" for row in body),
        "",
    ]


def summarize(output: str | pathlib.Path) -> str:
    """Write e3_summary.md from the saved records and return its text."""
    output = pathlib.Path(output)
    rows = _read(output / "e3_edges.csv")
    states = _read(output / "e3_status.csv")
    closures = _read(output / "e3_ac3.csv")
    agreed = sum(record["verified"] == "True" for record in states + closures)
    lines = [
        "# E3 measured results",
        "",
        "Generated by `python -m csp.experiments.e3_edges`; do not edit.",
        f"The independent checker confirmed {agreed} of "
        f"{len(states) + len(closures)} results: {len(states)} solver runs "
        "against exhaustive enumeration,",
        f"and {len(closures)} AC-3 runs against its own arc-consistency "
        "fixpoint.",
        "Counters follow docs/API.md. Seed 0; every run is deterministic.",
        "",
        "## 1. Arc consistency is not satisfiability",
        "",
        "AC-3 alone, on the initial domains, with no search:",
        "",
    ]
    lines += _table(
        [
            "Instance",
            "Variables",
            "Domain values",
            "Deleted by AC-3",
            "AC-3 checks",
            "Arc consistent",
            "Solutions (exhaustive)",
        ],
        [
            [
                record["instance"],
                record["n"],
                record["domain_values"],
                record["values_pruned"],
                record["constraint_checks"],
                "yes" if record["arc_consistent"] == "True" else "no",
                record["reference_count"],
            ]
            for record in closures
        ],
    )
    lines += ["Search needed to prove the triangle has no coloring:", ""]
    labels = {
        tuple(config.values()): label
        for label, config in solver.CONFIGS.items()
    }
    header = ["Config", "select", "order", "infer", *_COUNTERS]
    lines += _table(
        header,
        [
            [
                labels[row["select"], row["order"], row["infer"]],
                row["select"],
                row["order"],
                row["infer"],
                *(row[field] for field in _COUNTERS),
            ]
            for row in rows
            if row["instance"] == "triangle2"
        ],
    )
    lines += [
        "## 2. K4 with three colors",
        "",
        "Each line groups the six variable and value orderings (static, mrv,",
        "mrv+degree, each with static or lcv values) at one inference level.",
        "",
    ]
    body = []
    for infer in _INFERENCES:
        group = [
            row
            for row in rows
            if row["instance"] == "k4" and row["infer"] == infer
        ]
        body.append(
            [
                infer,
                len(group),
                *(_span([int(row[f]) for row in group]) for f in _COUNTERS),
            ]
        )
    lines += _table(["infer", "Orderings", *_COUNTERS], body)
    lines += [
        "## 3. Tasmania declared first or last",
        "",
        "Value order is static. Each cell is first / last.",
        "",
    ]
    for name, _, _, description in _TASMANIA:
        by_key = {
            (row["instance"], row["select"], row["infer"]): row
            for row in rows
            if row["instance"].startswith(f"{name}_T_")
        }
        body = []
        for select, infer in itertools.product(_SELECTIONS, _INFERENCES):
            first = by_key[f"{name}_T_first", select, infer]
            last = by_key[f"{name}_T_last", select, infer]
            body.append(
                [
                    select,
                    infer,
                    *(f"{first[f]} / {last[f]}" for f in _COUNTERS),
                ]
            )
        lines += [f"{name}: {description}.", ""]
        lines += _table(["select", "infer", *_COUNTERS], body)
    text = "\n".join(lines).rstrip() + "\n"
    (output / "e3_summary.md").write_text(text, encoding="utf-8")
    return text


def search_tree(model: csp.CSP) -> list[dict[str, Any]]:
    """Record every assignment tried by static search without inference.

    A value-ordering callback observes each expanded node and returns the
    candidates unchanged, so the search and its four counters are the same
    as an ordinary static run. The record is cross-checked against those
    counters before it is returned.

    Args:
        model: An unsatisfiable instance, so every expanded node fails.

    Returns:
        One record per attempt, grouped by expanded node in the order the
        nodes were expanded: the partial assignment it extends, the variable
        and value tried, and the assigned neighbors it conflicts with (empty
        when the attempt was accepted).

    Raises:
        ValueError: The model has a solution or the replay disagrees with
            the ordinary run.
    """
    expanded: list[tuple[str, dict[str, csp.Value], tuple[csp.Value, ...]]] = []

    def observe(
        name: str,
        assignment: Mapping[str, csp.Value],
        domains: object,
        candidates: tuple[csp.Value, ...],
    ) -> tuple[csp.Value, ...]:
        del domains
        expanded.append((name, dict(assignment), candidates))
        return candidates

    observed = solver.backtrack(model, value_orderer=observe)
    plain = solver.backtrack(model)
    attempts = []
    for name, parent, candidates in expanded:
        for value in candidates:
            conflicts = [
                next(v for v in item.variables if v != name)
                for item in checker.violations(model, {**parent, name: value})
                if item.kind == "constraint"
            ]
            attempts.append(
                {
                    "parent": parent,
                    "variable": name,
                    "value": value,
                    "conflicts": conflicts,
                }
            )
    replayed, ordinary = (
        tuple(getattr(result, field) for field in _COUNTERS)
        for result in (observed, plain)
    )
    if (
        plain.solved
        or replayed != ordinary
        or len(attempts) != plain.assignments
        or len(expanded) != plain.backtracks
    ):
        raise ValueError("Replay disagrees with the static search")
    return attempts


def _style(ax: Any, title: str) -> None:
    """Apply recessive axes: hairline grid, no box, muted tick labels."""
    ax.set_title(title, loc="left", fontsize=10, color=_INK)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(_AXIS)
    ax.yaxis.grid(True, color=_GRID, linewidth=0.8)
    ax.yaxis.get_major_locator().set_params(integer=True)
    ax.set_axisbelow(True)
    ax.tick_params(colors=_MUTED, length=0, labelsize=8)


def _plot_triangle(
    plt: Any,
    rows: list[dict[str, str]],
    closures: list[dict[str, str]],
    path: pathlib.Path,
) -> None:
    """Draw the arc-consistent triangle beside its failed search tree.

    The numbers in both titles come from the saved records. The tree is a
    replay of the static search, which must agree with those records.
    """
    model = problems.triangle2()
    closure = solver.ac3(model)
    attempts = search_tree(model)
    (propagated,) = [r for r in closures if r["instance"] == "triangle2"]
    (searched,) = [
        row
        for row in rows
        if row["instance"] == "triangle2"
        and (row["select"], row["order"], row["infer"])
        == ("static", "static", "none")
    ]
    if int(propagated["values_pruned"]) != closure.values_pruned or int(
        searched["assignments"]
    ) != len(attempts):
        raise ValueError("Saved E3 records disagree with the replayed search")
    deleted, total = propagated["values_pruned"], propagated["domain_values"]
    tried, failed = searched["assignments"], searched["backtracks"]
    solutions = propagated["reference_count"]
    colors = {0: _BLUE, 1: _ORANGE}
    fig, (graph, tree) = plt.subplots(
        1,
        2,
        figsize=(10, 4.2),
        layout="constrained",
        gridspec_kw={"width_ratios": (1, 2.1)},
    )
    for ax in (graph, tree):
        ax.set_axis_off()
    graph.set_title(
        f"AC-3 alone deletes {deleted} of {total} values",
        loc="left",
        fontsize=10,
        color=_INK,
    )
    corners = {"A": (0.5, 0.86), "B": (0.14, 0.3), "C": (0.86, 0.3)}
    for first, second in itertools.combinations(model.variables, 2):
        (x1, y1), (x2, y2) = corners[first], corners[second]
        graph.plot([x1, x2], [y1, y2], color=_AXIS, linewidth=1.2, zorder=1)
        graph.text(
            (x1 + x2) / 2,
            (y1 + y2) / 2,
            "≠",
            ha="center",
            va="center",
            color=_MUTED,
            fontsize=11,
            bbox={"facecolor": "white", "edgecolor": "none", "pad": 1.5},
        )
    for name, (x, y) in corners.items():
        graph.scatter(
            [x], [y], s=620, color="white", edgecolor=_INK, linewidth=1.2
        )
        graph.text(x, y, name, ha="center", va="center", color=_INK)
        values = csp.ordered(closure.domains[name])
        for offset, value in enumerate(values):
            graph.scatter(
                [x + 0.075 * (offset - (len(values) - 1) / 2)],
                [y - 0.15],
                s=110,
                marker="s",
                color=colors[value],
            )
    graph.text(
        0.5,
        0.02,
        "Every value keeps a partner across every edge,\n"
        "so propagation alone reports nothing wrong.",
        ha="center",
        va="bottom",
        color=_MUTED,
        fontsize=8.5,
    )
    graph.set_xlim(0, 1)
    graph.set_ylim(0, 1)

    tree.set_title(
        f"Search still has to prove it: {tried} assignments, "
        f"{failed} backtracks, {solutions} solutions",
        loc="left",
        fontsize=10,
        color=_INK,
    )
    depth = {name: level for level, name in enumerate(model.variables, 1)}
    children: dict[tuple, list[dict[str, Any]]] = {}
    for attempt in attempts:
        key = tuple(sorted(attempt["parent"].items()))
        children.setdefault(key, []).append(attempt)
    leaves = itertools.count()

    def place(assignment: dict[str, csp.Value]) -> float:
        """Lay out a subtree and return the x position of its root."""
        below = children.get(tuple(sorted(assignment.items())), [])
        if not below:
            return float(next(leaves))
        xs = []
        for attempt in below:
            name, value = attempt["variable"], attempt["value"]
            child = {**assignment, name: value}
            x = float(next(leaves)) if attempt["conflicts"] else place(child)
            attempt["x"], attempt["y"] = x, -depth[name]
            xs.append(x)
        x = sum(xs) / len(xs)
        y = -depth[below[0]["variable"]] + 1
        for attempt in below:
            tree.plot(
                [x, attempt["x"]],
                [y, attempt["y"]],
                color=_AXIS,
                linewidth=1.2,
                zorder=1,
            )
        return x

    root = place({})
    tree.scatter([root], [0], s=90, color=_INK, zorder=2)
    tree.text(root, 0.2, "start", ha="center", color=_MUTED, fontsize=8.5)
    for attempt in attempts:
        x, y, value = attempt["x"], attempt["y"], attempt["value"]
        rejected = bool(attempt["conflicts"])
        tree.scatter(
            [x],
            [y],
            s=260,
            color="white" if rejected else colors[value],
            edgecolor=colors[value],
            linewidth=2,
            zorder=2,
        )
        label = attempt["variable"] + f"={value}"
        if rejected:
            tree.text(
                x, y, "×", ha="center", va="center", color=_CONFLICT, zorder=3
            )
            label += "\nclashes with " + ", ".join(attempt["conflicts"])
        tree.text(
            x, y - 0.24, label, ha="center", va="top", color=_INK, fontsize=8
        )
    legend = [
        plt.Line2D([], [], marker="o", linestyle="", color=_BLUE, markersize=9),
        plt.Line2D(
            [], [], marker="o", linestyle="", color=_ORANGE, markersize=9
        ),
        plt.Line2D(
            [],
            [],
            marker="x",
            linestyle="",
            color=_CONFLICT,
            markersize=7,
        ),
    ]
    tree.legend(
        legend,
        ["color 0", "color 1", "rejected by a constraint"],
        loc="lower center",
        bbox_to_anchor=(0.5, -0.06),
        ncols=3,
        frameon=False,
        fontsize=8.5,
        labelcolor=_INK,
    )
    tree.set_xlim(-0.6, next(leaves) - 0.4)
    tree.set_ylim(-len(model.variables) - 1.25, 0.5)
    fig.savefig(path, dpi=200)
    plt.close(fig)


def _plot_k4(plt: Any, rows: list[dict[str, str]], path: pathlib.Path) -> None:
    """Draw one bar per K4 run, grouped by inference level."""
    fig, axes = plt.subplots(1, 3, figsize=(10, 3.4), layout="constrained")
    titles = ("Backtracks", "Assignments", "Constraint checks")
    width = 0.13
    for ax, field, title in zip(axes, _COUNTERS, titles, strict=False):
        _style(ax, title)
        top = 0
        for group, infer in enumerate(_INFERENCES):
            values = [
                int(row[field])
                for row in rows
                if row["instance"] == "k4" and row["infer"] == infer
            ]
            offsets = [
                group + width * (i - (len(values) - 1) / 2)
                for i in range(len(values))
            ]
            ax.bar(offsets, values, width=width * 0.82, color=_BLUE)
            ax.text(
                group,
                max(values),
                _span(values).replace(" to ", "–"),
                ha="center",
                va="bottom",
                color=_INK,
                fontsize=8.5,
            )
            top = max(top, *values)
        ax.set_xticks(range(3), ("no inference", "FC", "MAC"))
        ax.set_ylim(0, top * 1.14)
    fig.suptitle(
        "K4 with 3 colors has no solution. Each group holds the 6 variable "
        "and value orderings at one inference level:\nstatic, static+LCV, "
        "MRV, MRV+LCV, MRV+degree, MRV+degree+LCV.",
        x=0.01,
        ha="left",
        fontsize=9,
        color=_MUTED,
    )
    fig.savefig(path, dpi=200)
    plt.close(fig)


def _plot_tasmania(
    plt: Any, rows: list[dict[str, str]], path: pathlib.Path
) -> None:
    """Compare Tasmania declared first and last in three search settings."""
    shown = (
        ("static", "none", "static"),
        ("static", "fc", "static\n+FC"),
        ("static", "mac", "static\n+MAC"),
        ("mrv", "none", "MRV"),
        ("mrv+degree", "none", "MRV\n+degree"),
    )
    series = (
        ("first", -0.2, _BLUE, "Tasmania declared first"),
        ("last", 0.2, _ORANGE, "Tasmania declared last"),
    )
    by_key = {
        (row["instance"], row["select"], row["infer"]): int(row["assignments"])
        for row in rows
    }
    fig, axes = plt.subplots(1, 3, figsize=(10, 3.6), layout="constrained")
    for ax, (name, _, _, description) in zip(axes, _TASMANIA, strict=True):
        _style(ax, description[0].upper() + description[1:])
        top = 0
        for position, offset, color, label in series:
            values = [
                by_key[f"{name}_T_{position}", select, infer]
                for select, infer, _ in shown
            ]
            bars = ax.bar(
                [index + offset for index in range(len(shown))],
                values,
                width=0.36,
                color=color,
                label=label,
            )
            ax.bar_label(bars, fontsize=7.5, color=_INK, padding=2)
            top = max(top, *values)
        ax.set_xticks(range(len(shown)), [label for _, _, label in shown])
        ax.set_ylim(0, top * 1.14)
    axes[0].set_ylabel("Assignments tried", color=_MUTED, fontsize=8.5)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(
        handles,
        labels,
        loc="outside upper left",
        ncols=2,
        frameon=False,
        fontsize=9,
        labelcolor=_INK,
    )
    fig.savefig(path, dpi=200)
    plt.close(fig)


def plot(output: str | pathlib.Path) -> None:
    """Write one figure per edge case from the saved records.

    The triangle's search tree is the one part that is replayed live; it is
    checked against the saved records before anything is drawn.
    """
    # Plotting is optional for the experiment and the checker.
    import matplotlib  # pylint: disable=import-outside-toplevel

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # pylint: disable=import-outside-toplevel

    output = pathlib.Path(output)
    rows = _read(output / "e3_edges.csv")
    closures = _read(output / "e3_ac3.csv")
    with plt.rc_context({"font.family": "DejaVu Sans"}):
        _plot_triangle(plt, rows, closures, output / "e3_triangle.png")
        _plot_k4(plt, rows, output / "e3_k4.png")
        _plot_tasmania(plt, rows, output / "e3_tasmania.png")


def confirmed(output: str | pathlib.Path) -> bool:
    """Return whether every saved E3 record carries the checker's approval."""
    output = pathlib.Path(output)
    records = _read(output / "e3_status.csv") + _read(output / "e3_ac3.csv")
    return bool(records) and all(r["verified"] == "True" for r in records)


def main() -> None:
    """Run E3, summarize it, render its figures and report verification."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=pathlib.Path, default=pathlib.Path("results")
    )
    parser.add_argument("--plot-only", action="store_true")
    args = parser.parse_args()
    if not args.plot_only:
        run(args.output)
    print(summarize(args.output))
    try:
        plot(args.output)
    except ImportError:
        print("Plots require: python -m pip install -r requirements.txt")
    if not confirmed(args.output):
        raise SystemExit("E3 verification failed: see e3_status.csv")


if __name__ == "__main__":
    main()
