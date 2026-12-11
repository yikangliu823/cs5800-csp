"""Figures and summary tables for E4 and E5, drawn from the recorded runs.

No model is called. The module reads the result folders named below, scores
the E5 searches with `e5_rescore`, and writes two figures and two tables:

    e5_llm_order.png   backtracks of every model-ordered search beside the
                       three baselines, and how often the model's first value
                       could still reach a solution, by queens left to place
    e4_llm_direct.png  outcomes of the direct answers by number of variables
    e5_summary.csv     one row per board
    e4_summary.csv     one row per instance family

With `--slides` it also writes the three panels one to a file and without
their titles (`slide_e5_backtracks.png`, `slide_e5_first_value.png`,
`slide_e4_outcomes.png`), drawn to be shown at twice their size on a slide.

Run:
    python -m pip install -r requirements.txt
    python -m csp.experiments.e45_figures --results results
    python -m csp.experiments.e45_figures --results results --slides
"""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
import csv
import pathlib
import statistics

from csp.experiments import e5_rescore as rescore

# Every medium-effort search that was run to its end, by output folder.
MEDIUM_RUNS = (
    "e5_large_full",
    "e5_large_r2_full",
    "e5_held_full",
    *(f"e5_rep{index}" for index in range(1, 9)),
)
# High effort put to single positions: 8 to 10 queens left, then 11 or more.
REASK_BAND = "e5_full_reask_high"
REASK_FAR = "e5_far_reask_high"
# Family name and the folder under the results directory that holds its
# calls. The textbook family is read from the run with the corrected prompt.
E4_FAMILIES = (
    ("textbook", "e4_textbook_fix"),
    ("random", "."),
    ("nocert", "nocert"),
    ("k4pair", "k4pair"),
    ("scale", "e4_scale"),
    ("xl", "e4_xl"),
    ("twin", "e4_twin"),
)
RIGHT = ("correct_solution", "correct_unsat")
NO_ANSWER = ("no_answer", "unparseable")

MODEL = "#0072B2"
HIGH = "#E08A00"
ALARM = "#D55E00"
LCV = "#3A3A3A"
STATIC = "#8C8C8C"
RANDOM = "#B8B8B8"
NOTE = "#5A5A5A"
STYLE = {
    "font.family": "DejaVu Sans",
    "font.size": 9,
    "axes.titlesize": 9,
    "axes.labelsize": 9,
    "legend.fontsize": 8,
    "xtick.labelsize": 7,
    "ytick.labelsize": 7,
    "axes.titleweight": "normal",
    "axes.titlelocation": "left",
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.linewidth": 0.8,
    "xtick.direction": "out",
    "ytick.direction": "out",
    "legend.frameon": False,
    "savefig.dpi": 400,
    "savefig.bbox": "tight",
}
# Type sizes of the slide panels. Shown 6.9 in wide on a 13.33 in slide,
# nearly twice the size they are drawn at, their smallest text is 18 pt.
SLIDE_SIZES = {
    "font.size": 11,
    "axes.titlesize": 11,
    "axes.labelsize": 11,
    "legend.fontsize": 10,
    "xtick.labelsize": 10,
    "ytick.labelsize": 10,
}
SLIDE_PANELS = (
    "slide_e5_backtracks.png",
    "slide_e5_first_value.png",
    "slide_e4_outcomes.png",
)


def _read(path: pathlib.Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def wilson(hits: int, total: int) -> tuple[float, float]:
    """Return the 95% Wilson interval of a share, as two fractions."""
    if not total:
        return 0.0, 1.0
    z = 1.959964
    share = hits / total
    scale = 1 + z * z / total
    centre = (share + z * z / (2 * total)) / scale
    half = (
        z
        * (share * (1 - share) / total + z * z / (4 * total * total)) ** 0.5
        / scale
    )
    return max(0.0, centre - half), min(1.0, centre + half)


def e5_data(results: pathlib.Path) -> dict[str, object]:
    """Collect what the E5 figure and table show.

    Returns the backtracks of every finished medium search by board, the
    baselines of each board, and the risky decisions by queens left: those
    the medium searches met, and the positions put to high effort.
    """
    rows, accounts = rescore.load([results / name for name in MEDIUM_RUNS])
    boards: dict[int, dict[str, object]] = {}
    for entry in accounts:
        if not entry["completed"]:
            continue
        size = int(str(entry["instance"])[7:])
        board = boards.setdefault(
            size, {"model": [], "random": list(entry["random"]), "ranks": []}
        )
        board["model"].append(int(entry["backtracks"]))
        board["ranks"].append(
            rescore.midrank(int(entry["backtracks"]), entry["random"])
        )
    for name in MEDIUM_RUNS:
        for row in _read(results / name / "e5.csv"):
            if row["order"] in ("static", "lcv") and int(row["n"]) in boards:
                seen = boards[int(row["n"])].setdefault(row["order"], set())
                seen.add(int(row["backtracks"]))
    for size, board in boards.items():
        for order in ("static", "lcv"):
            if len(board[order]) != 1:
                raise SystemExit(
                    f"nqueens{size}: the runs disagree on {order}'s backtracks"
                )
            board[order] = next(iter(board[order]))
    medium: dict[int, dict[str, float]] = {}
    for row in rows:
        if not 0 < int(row["n_alive"]) < int(row["n_candidates"]):
            continue
        cell = medium.setdefault(
            int(row["queens_left"]),
            {"asks": 0, "alive": 0, "lcv": 0, "chance": 0.0},
        )
        cell["asks"] += 1
        cell["alive"] += bool(row["model_first_alive"])
        cell["lcv"] += bool(row["lcv_first_alive"])
        cell["chance"] += int(row["n_alive"]) / int(row["n_candidates"])
    high: dict[int, dict[str, int]] = {}
    for folder, low, top in ((REASK_BAND, 8, 10), (REASK_FAR, 11, 99)):
        for row in _read(results / folder / "e5_reask.csv"):
            left = int(row["queens_left"])
            if not low <= left <= top:
                continue
            cell = high.setdefault(left, {"asks": 0, "alive": 0})
            cell["asks"] += 1
            # A reply without an ordering is not a live first value.
            cell["alive"] += row["model_first_alive"] == "True"
    return {"boards": boards, "medium": medium, "high": high}


def e4_data(results: pathlib.Path) -> dict[str, list[dict[str, str]]]:
    """Return every direct-answer call, by family."""
    calls = {}
    for family, folder in E4_FAMILIES:
        rows = _read(results / folder / "e4.csv")
        calls[family] = [row for row in rows if row["family"] == family]
        if not calls[family]:
            raise SystemExit(f"{results / folder / 'e4.csv'}: no {family} rows")
    return calls


def _kind(row: Mapping[str, str]) -> str:
    if row["outcome"] in RIGHT:
        return "right"
    return "none" if row["outcome"] in NO_ANSWER else "wrong"


def e5_table(data: Mapping[str, object]) -> list[dict[str, object]]:
    """One row per board: the model's searches beside the baselines."""
    table = []
    for size, board in sorted(data["boards"].items()):
        model = sorted(board["model"])
        middle = statistics.median(board["random"])
        quarters = statistics.quantiles(
            board["random"], n=4, method="inclusive"
        )
        table.append(
            {
                "board": f"nqueens{size}",
                "searches": len(model),
                "no_backtrack": sum(1 for value in model if value == 0),
                "model_median": statistics.median(model),
                "model_least": model[0],
                "model_most": model[-1],
                "random_median": middle,
                "random_q1": quarters[0],
                "random_q3": quarters[2],
                "lcv": board["lcv"],
                "static": board["static"],
                "above_random_median": sum(
                    1 for value in model if value > middle
                ),
                "mean_rank": round(statistics.mean(board["ranks"]), 3),
            }
        )
    return table


def e4_table(
    calls: Mapping[str, Sequence[Mapping[str, str]]],
) -> list[dict[str, object]]:
    """One row per family, and one for all calls."""
    table = []
    for family, rows in [*calls.items(), ("all", sum(calls.values(), []))]:
        kinds = [_kind(row) for row in rows]
        table.append(
            {
                "family": family,
                "instances": len({row["instance"] for row in rows}),
                "calls": len(rows),
                "right": kinds.count("right"),
                "wrong_answer": kinds.count("wrong"),
                "no_answer": kinds.count("none"),
            }
        )
    return table


def _write(path: pathlib.Path, table: Sequence[Mapping[str, object]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(table[0]))
        writer.writeheader()
        writer.writerows(table)


def _count_ticks(value: float, _position: object = None) -> str:
    if value >= 1000000:
        return f"{value / 1000000:g}M"
    if value >= 1000:
        return f"{value / 1000:g}k"
    return f"{value:g}"


def _pooled(
    cells: Mapping[int, Mapping[str, float]], keys: Sequence[str]
) -> dict[int, dict[str, float]]:
    """Pool the sparse ends: 2 to 4 queens left, and 12 or 13."""
    pooled: dict[int, dict[str, float]] = {}
    for left, cell in cells.items():
        place = min(max(left, 4), 12)
        target = pooled.setdefault(place, dict.fromkeys(keys, 0))
        for key in keys:
            target[key] += cell[key]
    return pooled


def _bars(
    shares: Sequence[float], bounds: Sequence[tuple[float, float]]
) -> list[list[float]]:
    """Turn intervals given as fractions into error-bar lengths in percent."""
    return [
        [
            max(0.0, s - 100 * low)
            for s, (low, _) in zip(shares, bounds, strict=True)
        ],
        [
            max(0.0, 100 * top - s)
            for s, (_, top) in zip(shares, bounds, strict=True)
        ],
    ]


def panel_backtracks(
    left: object, data: Mapping[str, object], *, title: bool = True
) -> None:
    """Draw every search of every board beside the baselines on one axes."""
    from matplotlib import ticker  # pylint: disable=import-outside-toplevel
    import matplotlib.pyplot as plt  # pylint: disable=import-outside-toplevel

    boards = data["boards"]
    sizes = sorted(boards)
    quarters = {
        size: statistics.quantiles(
            boards[size]["random"], n=4, method="inclusive"
        )
        for size in sizes
    }
    left.fill_between(
        sizes,
        [quarters[size][0] for size in sizes],
        [quarters[size][2] for size in sizes],
        color=RANDOM,
        alpha=0.45,
        linewidth=0,
        label="random order",
    )
    left.plot(
        sizes,
        [statistics.median(boards[size]["random"]) for size in sizes],
        color=STATIC,
        linewidth=1.2,
    )
    left.plot(
        sizes,
        [boards[size]["static"] for size in sizes],
        linestyle="none",
        marker="s",
        markersize=4.5,
        markerfacecolor="none",
        markeredgecolor=STATIC,
        zorder=5,
        label="fixed order",
    )
    left.plot(
        sizes,
        [boards[size]["lcv"] for size in sizes],
        linestyle="none",
        marker="D",
        markersize=4.5,
        color=LCV,
        label="LCV",
    )
    for size in sizes:
        model = sorted(boards[size]["model"])
        spread = [
            (index - (len(model) - 1) / 2) * 0.055
            for index in range(len(model))
        ]
        left.plot(
            [size + offset for offset in spread],
            model,
            linestyle="none",
            marker="o",
            markersize=3.2,
            color=MODEL,
            alpha=0.55,
            markeredgewidth=0,
            label="model search" if size == sizes[0] else None,
        )
        middle = statistics.median(model)
        left.plot(
            [size - 0.34, size + 0.34],
            [middle, middle],
            color=MODEL,
            linewidth=2.0,
            solid_capstyle="butt",
            label="model median" if size == sizes[0] else None,
        )
    left.set_yscale("symlog", linthresh=1, linscale=0.6)
    left.set_ylim(-0.35, 3000000)
    left.set_yticks([0, 1, 10, 100, 1000, 10000, 100000, 1000000])
    left.yaxis.set_major_formatter(ticker.FuncFormatter(_count_ticks))
    left.yaxis.set_minor_locator(ticker.NullLocator())
    left.set_xticks(sizes)
    left.set_xlim(sizes[0] - 0.6, sizes[-1] + 0.6)
    left.set_xlabel("Board size (queens)")
    left.set_ylabel("Backtracks to a solution")
    worse = sum(
        1
        for size in sizes
        if statistics.median(boards[size]["model"])
        > statistics.median(boards[size]["random"])
    )
    if title:
        left.set_title(
            f"The model's order is worse than a\nrandom order on "
            f"{worse} of {len(sizes)} boards"
        )
    handles, labels = left.get_legend_handles_labels()
    order = [
        labels.index(name)
        for name in (
            "model search",
            "model median",
            "random order",
            "LCV",
            "fixed order",
        )
    ]
    left.legend(
        [handles[index] for index in order],
        [labels[index] for index in order],
        loc="upper left",
        bbox_to_anchor=(0.0, 1.0),
        handlelength=1.4,
        labelspacing=0.25,
        borderaxespad=0.2,
    )
    left.text(
        0.99,
        0.985,
        "fewer is better",
        transform=left.transAxes,
        ha="right",
        va="top",
        fontsize=plt.rcParams["legend.fontsize"],
        color=NOTE,
    )


def panel_first_value(
    right: object, data: Mapping[str, object], *, title: bool = True
) -> None:
    """Draw how often the first value was alive, by queens left to place."""
    medium = _pooled(data["medium"], ("asks", "alive", "lcv", "chance"))
    lefts = sorted(medium)
    shares = [100 * medium[k]["alive"] / medium[k]["asks"] for k in lefts]
    bounds = [wilson(medium[k]["alive"], medium[k]["asks"]) for k in lefts]
    right.plot(
        lefts,
        [100 * medium[k]["chance"] / medium[k]["asks"] for k in lefts],
        color=RANDOM,
        linewidth=1.2,
        linestyle=(0, (1, 1.2)),
        label="random value",
    )
    right.plot(
        lefts,
        [100 * medium[k]["lcv"] / medium[k]["asks"] for k in lefts],
        color=LCV,
        linewidth=1.0,
        linestyle=(0, (4, 2)),
        marker="D",
        markersize=3.2,
        label="LCV's value",
    )
    right.errorbar(
        lefts,
        shares,
        yerr=_bars(shares, bounds),
        color=MODEL,
        linewidth=1.6,
        marker="o",
        markersize=4.2,
        elinewidth=0.8,
        capsize=1.8,
        label="medium effort",
    )
    high = _pooled(data["high"], ("asks", "alive"))
    tops = sorted(high)
    high_shares = [100 * high[k]["alive"] / high[k]["asks"] for k in tops]
    high_bounds = [wilson(high[k]["alive"], high[k]["asks"]) for k in tops]
    right.errorbar(
        [k + 0.18 for k in tops],
        high_shares,
        yerr=_bars(high_shares, high_bounds),
        color=HIGH,
        linewidth=1.2,
        marker="s",
        markersize=4.0,
        elinewidth=0.8,
        capsize=1.8,
        label="high effort",
    )
    right.set_xticks(lefts)
    right.set_xticklabels(
        [{4: "2\u20134", 12: "12\u201313"}.get(k, str(k)) for k in lefts]
    )
    right.set_xlim(lefts[0] - 0.6, lefts[-1] + 0.7)
    right.set_ylim(-4, 104)
    right.set_yticks([0, 25, 50, 75, 100])
    right.set_xlabel("Queens still to place")
    right.set_ylabel("First value can reach a solution (%)")
    if title:
        right.set_title(
            "The model's first value is reliable\nonly late in the search"
        )
    right.legend(
        loc="lower left",
        handlelength=2.2,
        labelspacing=0.25,
        borderaxespad=0.2,
    )


def draw_e5(data: Mapping[str, object]):
    """Draw the two E5 panels and return the figure."""
    import matplotlib.pyplot as plt  # pylint: disable=import-outside-toplevel

    fig, (left, right) = plt.subplots(
        1, 2, figsize=(6.5, 2.85), layout="constrained"
    )
    panel_backtracks(left, data)
    panel_first_value(right, data)
    for axis, letter in ((left, "a"), (right, "b")):
        axis.text(
            -0.17,
            1.13,
            letter,
            transform=axis.transAxes,
            fontsize=plt.rcParams["font.size"] + 1,
            fontweight="bold",
            va="bottom",
        )
    return fig


def panel_outcomes(
    axis: object,
    calls: Mapping[str, Sequence[Mapping[str, str]]],
    *,
    title: bool = True,
    cue_rise: float = 3.4,
) -> None:
    """Draw the outcomes of the direct answers by size on one axes.

    `cue_rise` is how far above the bars, in calls, the caption of the
    counts is written; larger type needs more.
    """
    import matplotlib.pyplot as plt  # pylint: disable=import-outside-toplevel

    counts: dict[int, dict[str, int]] = {}
    for family in ("scale", "xl"):
        for row in calls[family]:
            cell = counts.setdefault(
                int(row["n"]), {"right": 0, "wrong": 0, "none": 0}
            )
            cell[_kind(row)] += 1
    sizes = sorted(counts)
    places = range(len(sizes))
    right = [counts[size]["right"] for size in sizes]
    wrong = [counts[size]["wrong"] for size in sizes]
    none = [counts[size]["none"] for size in sizes]
    axis.bar(places, right, width=0.72, color="#C9D6E3", label="right")
    axis.bar(
        places,
        wrong,
        width=0.72,
        bottom=right,
        color=ALARM,
        label="wrong answer",
    )
    axis.bar(
        places,
        none,
        width=0.72,
        bottom=[a + b for a, b in zip(right, wrong, strict=True)],
        color="white",
        edgecolor=NOTE,
        linewidth=0.6,
        hatch="////",
        label="no answer (token cap)",
    )
    for place, size in zip(places, sizes, strict=True):
        failed = counts[size]["wrong"] + counts[size]["none"]
        total = sum(counts[size].values())
        axis.text(
            place,
            total + 0.6,
            f"{failed}",
            ha="center",
            va="bottom",
            fontsize=plt.rcParams["legend.fontsize"],
            color=NOTE,
        )
    axis.text(
        -0.45,
        sum(counts[sizes[0]].values()) + cue_rise,
        "calls not right, of 30",
        fontsize=plt.rcParams["legend.fontsize"],
        color=NOTE,
        va="bottom",
    )
    axis.set_xticks(list(places))
    axis.set_xticklabels([str(size) for size in sizes])
    axis.set_ylim(0, 38)
    axis.set_yticks([0, 10, 20, 30])
    axis.set_xlabel("Variables in the 3-colouring instance")
    axis.set_ylabel("Calls")
    last = counts[sizes[-1]]
    if title:
        axis.set_title(
            "Answering alone: scattered errors up to "
            f"{sizes[-2]}\nvariables, {last['wrong'] + last['none']} of "
            f"{sum(last.values())} calls fail at {sizes[-1]}"
        )


def draw_e4(calls: Mapping[str, Sequence[Mapping[str, str]]]):
    """Draw the outcomes of the direct answers by size and return the figure."""
    import matplotlib.pyplot as plt  # pylint: disable=import-outside-toplevel

    fig, axis = plt.subplots(figsize=(3.5, 2.7), layout="constrained")
    panel_outcomes(axis, calls)
    fig.legend(
        loc="outside lower center",
        ncols=3,
        handlelength=1.2,
        columnspacing=1.0,
    )
    return fig


def draw_slide_panel(
    name: str,
    data: Mapping[str, object],
    calls: Mapping[str, Sequence[Mapping[str, str]]],
):
    """Draw one panel alone and without its title, for a slide."""
    import matplotlib.pyplot as plt  # pylint: disable=import-outside-toplevel

    with plt.rc_context(SLIDE_SIZES):
        fig, axis = plt.subplots(figsize=(3.7, 2.9), layout="constrained")
        if name == "slide_e5_backtracks.png":
            panel_backtracks(axis, data, title=False)
        elif name == "slide_e5_first_value.png":
            panel_first_value(axis, data, title=False)
            # At this type size the label is longer than the axis, so it is
            # written above it, and the legend no longer fits under the
            # curves.
            axis.set_title(axis.get_ylabel(), loc="left")
            axis.set_ylabel("")
            axis.get_legend().remove()
            fig.legend(
                loc="outside lower center",
                ncols=2,
                handlelength=2.2,
                columnspacing=1.0,
            )
        else:
            panel_outcomes(axis, calls, title=False, cue_rise=5.0)
            axis.set_ylim(0, 40)
            fig.legend(
                loc="outside lower center",
                ncols=2,
                handlelength=1.2,
                columnspacing=1.0,
            )
        # Ticks take their size when first drawn, so draw inside the context.
        fig.canvas.draw()
    return fig


def main() -> None:
    """Write the two figures and the two tables."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--results",
        type=pathlib.Path,
        default=pathlib.Path("results"),
        help="Directory that holds the result folders.",
    )
    parser.add_argument(
        "--output",
        type=pathlib.Path,
        default=None,
        help="Where to write; the results directory if not given.",
    )
    parser.add_argument(
        "--slides",
        action="store_true",
        help="Also write each panel alone, sized for a slide.",
    )
    args = parser.parse_args()
    output = args.output or args.results
    output.mkdir(parents=True, exist_ok=True)

    import matplotlib  # pylint: disable=import-outside-toplevel

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # pylint: disable=import-outside-toplevel

    plt.rcParams.update(STYLE)
    searches = e5_data(args.results)
    calls = e4_data(args.results)
    _write(output / "e5_summary.csv", e5_table(searches))
    _write(output / "e4_summary.csv", e4_table(calls))
    for name, figure in (
        ("e5_llm_order.png", draw_e5(searches)),
        ("e4_llm_direct.png", draw_e4(calls)),
    ):
        figure.savefig(output / name)
        plt.close(figure)
        print(f"wrote {output / name}")
    if args.slides:
        for name in SLIDE_PANELS:
            figure = draw_slide_panel(name, searches, calls)
            figure.savefig(output / name, dpi=600)
            plt.close(figure)
            print(f"wrote {output / name}")
    print(f"wrote {output / 'e5_summary.csv'} and {output / 'e4_summary.csv'}")


if __name__ == "__main__":
    main()
