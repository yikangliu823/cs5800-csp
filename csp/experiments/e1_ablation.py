"""Run the fixed E1 matrix with cooperative and process-level deadlines."""

import argparse
from collections.abc import Collection, Iterator, Mapping
import csv
import dataclasses
import datetime
import hashlib
import json
import math
import multiprocessing
from multiprocessing import connection
import pathlib
import platform
import subprocess
import time
from typing import Any, Literal, NotRequired, TypedDict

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
    "status",
    "complete",
    "solution_count",
    "validated",
    "error",
]
_QUEENS_SIZES = (8, 12, 16, 20, 25, 30)
_CONFIG_FIELDS = ("select", "order", "infer")
_JOIN_FIELDS = ("instance", *_CONFIG_FIELDS, "seed")
_WATCHDOG_GRACE = 5
_SHUTDOWN_GRACE = 0.5
_PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]
InstanceSpec = (
    tuple[Literal["queens"], int]
    | tuple[Literal["sudoku"], str, int]
    | tuple[Literal["australia", "usa48"]]
)


class _WorkerRecord(TypedDict):
    """A subprocess result that can also represent a crash or hard timeout."""

    stats: dict[str, Any] | None
    validated: bool | None
    error: str
    elapsed: NotRequired[float]


def instances() -> Iterator[tuple[str, int, InstanceSpec]]:
    """Yield the 14 named E1 instances with variable counts and constructors."""
    for size in _QUEENS_SIZES:
        yield f"nqueens_{size}", size, ("queens", size)
    for level in ("easy", "hard"):
        for index in range(3):
            yield f"sudoku_{level}_{index + 1}", 81, ("sudoku", level, index)
    yield "australia", 7, ("australia",)
    yield "usa48", 48, ("usa48",)


def make(spec: InstanceSpec) -> csp.CSP:
    """Construct a model from an instance specification in a fresh process."""
    if spec[0] == "queens":
        return problems.nqueens(spec[1])
    if spec[0] == "sudoku":
        return problems.sudoku(spec[1], index=spec[2])
    if spec[0] == "australia":
        return problems.australia()
    if spec[0] == "usa48":
        return problems.usa48()
    raise ValueError(f"Unknown instance: {spec!r}")


def validate(
    model: csp.CSP, solution: Mapping[str, csp.Value] | None
) -> bool | None:
    """Check completeness, exact domain types, and every modeled constraint."""
    if solution is None:
        return None
    if set(solution) != set(model.variables):
        return False
    for name in model.variables:
        value = solution[name]
        if type(value) not in (int, str) or value not in model.domains[name]:
            return False
    return all(
        model.constraint(name, solution[name], other, solution[other])
        for name in model.variables
        for other in model.neighbors[name]
    )


def _worker(
    pipe: connection.Connection,
    spec: InstanceSpec,
    config: Mapping[str, str],
    timeout: float,
    seed: int,
) -> None:
    with pipe:
        try:
            model = make(spec)
            result = solver.backtrack(
                model, timeout=timeout, seed=seed, **config
            )
            valid = validate(model, result.solution)
            if valid is False:
                raise RuntimeError("Invalid solver solution")
            record = {
                "stats": dataclasses.asdict(result),
                "validated": valid,
                "error": "",
            }
        # The supervisor records the exception from this process boundary.
        except Exception as exc:  # pylint: disable=broad-exception-caught
            record = {"stats": None, "validated": False, "error": repr(exc)}
        pipe.send(record)


def _validate_timeout(timeout: float) -> None:
    if not math.isfinite(timeout) or timeout < 0:
        raise ValueError("Timeout must be finite and nonnegative")


def isolated(
    spec: InstanceSpec,
    config: Mapping[str, str],
    timeout: float,
    seed: int,
) -> _WorkerRecord:
    """Run a trial in a spawned worker with a bounded shutdown on timeout."""
    _validate_timeout(timeout)
    context = multiprocessing.get_context("spawn")
    receive, send = context.Pipe(duplex=False)
    process = context.Process(
        target=_worker, args=(send, spec, config, timeout, seed)
    )
    started = time.perf_counter()
    try:
        process.start()
        send.close()
        remaining = max(
            0.0, started + timeout + _WATCHDOG_GRACE - time.perf_counter()
        )
        if receive.poll(remaining):
            try:
                return receive.recv()
            except EOFError:
                return {
                    "stats": None,
                    "validated": False,
                    "error": "Worker exited without result",
                }
        return {
            "stats": None,
            "validated": None,
            "error": "hard_timeout",
            "elapsed": time.perf_counter() - started,
        }
    finally:
        send.close()
        receive.close()
        if process.pid is not None:
            process.join(timeout=0)
            if process.is_alive():
                process.terminate()
                process.join(timeout=_SHUTDOWN_GRACE)
            if process.is_alive():
                process.kill()
                process.join(timeout=_SHUTDOWN_GRACE)
            if not process.is_alive():
                process.close()


def _provenance() -> tuple[str, dict[str, str]]:
    """Read revision and hashes relative to the running package."""
    try:
        revision = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=_PROJECT_ROOT,
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except (FileNotFoundError, subprocess.CalledProcessError):
        revision = "uncommitted"
    sources = sorted((_PROJECT_ROOT / "csp").rglob("*"))
    hashes = {
        path.relative_to(_PROJECT_ROOT).as_posix(): hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        for path in sources
        if path.is_file() and path.suffix in (".py", ".json")
    }
    return revision, hashes


def _rows(
    key: dict[str, Any], size: int, record: _WorkerRecord
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build one twelve-column measurement and its matching status record."""
    stats = record["stats"]
    if stats is None:
        status = "timeout" if record["error"] == "hard_timeout" else "error"
        return (
            {**key, "n": size, "seconds": record.get("elapsed", "")},
            {
                **key,
                "status": status,
                "complete": False,
                "validated": record["validated"],
                "error": record["error"],
            },
        )
    return (
        {
            **key,
            "n": size,
            **{field: stats[field] for field in CSV_FIELDS if field in stats},
        },
        {
            **key,
            **{
                field: stats[field]
                for field in ("status", "complete", "solution_count")
            },
            "validated": record["validated"],
            "error": "",
        },
    )


def run(
    output: str | pathlib.Path,
    timeout: float = 10,
    only: Collection[str] | None = None,
    seed: int = 0,
) -> None:
    """Write one CSV row per selected model and configuration, plus sidecars.

    Args:
        output: Results directory. Existing E1 files are replaced.
        timeout: Per-trial cooperative deadline in seconds.
        only: Optional collection of instance names to run.
        seed: Seed recorded for each solver invocation.
    """
    _validate_timeout(timeout)
    output = pathlib.Path(output)
    output.mkdir(parents=True, exist_ok=True)
    started = datetime.datetime.now(datetime.UTC).isoformat()
    revision, hashes = _provenance()
    with (
        (output / "e1_ablation.csv").open(
            "w", encoding="utf-8", newline=""
        ) as measurements,
        (output / "e1_status.csv").open(
            "w", encoding="utf-8", newline=""
        ) as statuses,
        (output / "e1_solutions.jsonl").open(
            "w", encoding="utf-8"
        ) as solutions,
    ):
        writer = csv.DictWriter(measurements, fieldnames=CSV_FIELDS)
        status_writer = csv.DictWriter(statuses, fieldnames=STATUS_FIELDS)
        writer.writeheader()
        status_writer.writeheader()
        for name, size, spec in instances():
            if only is not None and name not in only:
                continue
            for label, config in solver.CONFIGS.items():
                record = isolated(spec, config, timeout, seed)
                key = {"instance": name, **config, "seed": seed}
                row, status = _rows(key, size, record)
                if record["stats"] is not None:
                    solution = {**key, "solution": record["stats"]["solution"]}
                    solutions.write(json.dumps(solution) + "\n")
                    solutions.flush()
                writer.writerow(row)
                status_writer.writerow(status)
                measurements.flush()
                statuses.flush()
                print(name, label, status["status"], flush=True)
    metadata = {
        "started_utc": started,
        "finished_utc": datetime.datetime.now(datetime.UTC).isoformat(),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "processor": platform.processor(),
        "revision": revision,
        "source_sha256": hashes,
        "timeout_seconds": timeout,
        "watchdog_grace_seconds": _WATCHDOG_GRACE,
        "seed": seed,
        "count_all": False,
        "repetitions": 1,
    }
    (output / "e1_metadata.json").write_text(
        json.dumps(metadata, indent=2) + "\n", encoding="utf-8"
    )


def plot(output: str | pathlib.Path) -> None:
    """Write the all-instance ablation chart and the N-Queens scaling chart."""
    # Plotting is optional for the solver and the measurement runner.
    import matplotlib  # pylint: disable=import-outside-toplevel

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # pylint: disable=import-outside-toplevel

    output = pathlib.Path(output)
    with (output / "e1_ablation.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    with (output / "e1_status.csv").open(encoding="utf-8", newline="") as f:
        states = list(csv.DictReader(f))

    def key(row: dict[str, str]) -> tuple[str, ...]:
        return tuple(row[field] for field in _JOIN_FIELDS)

    by_key = {key(state): state for state in states}
    data = {}
    configurations = {
        tuple(config[field] for field in _CONFIG_FIELDS): label
        for label, config in solver.CONFIGS.items()
    }
    for row in rows:
        label = configurations[tuple(row[field] for field in _CONFIG_FIELDS)]
        data[row["instance"], label] = (row, by_key[key(row)])
    names = list(dict.fromkeys(row["instance"] for row in rows))
    fig, axes = plt.subplots(4, 4, figsize=(14, 11), layout="constrained")
    for ax, name in zip(axes.flat, names, strict=False):
        largest = 1
        for i, label in enumerate(solver.CONFIGS):
            row, state = data[name, label]
            if state["complete"] == "True":
                value = int(row["backtracks"]) + 1
                largest = max(largest, value)
                ax.bar(i, value, color=f"C{i}")
                ax.text(
                    i,
                    value,
                    str(value - 1),
                    ha="center",
                    va="bottom",
                    fontsize=7,
                )
            else:
                ax.text(
                    i,
                    1,
                    "T" if state["status"] == "timeout" else "E",
                    ha="center",
                    color="crimson",
                    fontweight="bold",
                )
        ax.set_title(name, fontsize=10)
        ax.set_xticks(range(6), solver.CONFIGS, fontsize=8)
        ax.set_yscale("log")
        ax.set_xlim(-0.6, 5.6)
        ax.set_ylim(0.7, largest * 2)
        ax.set_ylabel("Backtracks + 1", fontsize=8)
    for ax in list(axes.flat)[len(names) :]:
        ax.set_visible(False)
    fig.suptitle(
        "E1 incremental ablation | completed runs only\n"
        "Bar labels show raw counts. T = timeout, E = error.\n"
        "C0 Static | C1 MRV | C2 +Degree | C3 +FC | C4 MAC | C5 +LCV",
        fontsize=13,
    )
    fig.savefig(output / "e1_ablation.png", dpi=160)
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(9, 5), layout="constrained")
    markers = ("o", "s", "^", "D", "v", "x")
    line_styles = ("-", "--", ":", "-.", "-", "--")
    for index, label in enumerate(solver.CONFIGS):
        xs = []
        ys = []
        missing = []
        for n in _QUEENS_SIZES:
            row, state = data.get((f"nqueens_{n}", label), (None, None))
            xs.append(n)
            if state and state["complete"] == "True":
                ys.append(int(row["backtracks"]) + 1)
            else:
                ys.append(float("nan"))
                missing.append(str(n))
        missing_sizes = ", ".join(missing)
        suffix = f" (incomplete or missing: {missing_sizes})" if missing else ""
        ax.plot(
            xs,
            ys,
            label=label + suffix,
            linewidth=1.4,
            marker=markers[index],
            linestyle=line_styles[index],
            markerfacecolor="none",
            markersize=7,
        )
    ax.set_yscale("log")
    ax.set_xticks(_QUEENS_SIZES)
    ax.set_xlabel("Number of queens")
    ax.set_ylabel("Backtracks + 1 (log scale)")
    ax.set_title("N-Queens scaling | gaps are incomplete runs")
    ax.legend(fontsize=8)
    ax.grid(alpha=0.2)
    fig.savefig(output / "e1_nqueens.png", dpi=160)
    plt.close(fig)


def main() -> None:
    """Parse a trial deadline and destination, run E1, and render its plots."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeout", type=float, default=10)
    parser.add_argument(
        "--output", type=pathlib.Path, default=pathlib.Path("results")
    )
    parser.add_argument("--plot-only", action="store_true")
    args = parser.parse_args()
    if not args.plot_only:
        run(args.output, args.timeout)
    try:
        plot(args.output)
    except ImportError:
        print("Plots require: python -m pip install -r requirements.txt")


if __name__ == "__main__":
    main()
