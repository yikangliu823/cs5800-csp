"""E4: does a language model answering alone produce verifiable assignments?

The model is asked to solve each instance outright. C's checker decides every
outcome; the model's own confidence is never consulted. Ground truth for which
instances are satisfiable comes from results/known_answers.md, established
independently by C from published counts and two external solvers.

Run:
    python -m csp.experiments.e4_llm_direct --dry-run
    python -m csp.experiments.e4_llm_direct --model <id> --repeats 5
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import argparse
import csv
import dataclasses
import json
import pathlib

from csp import checker, csp as model_module, problems
from csp import solver
from csp.experiments import _llm

CSV_FIELDS = [
    "instance",
    "n",
    "truth",
    "repeat",
    "model",
    "provider",
    "temperature",
    "claim",
    "outcome",
    "violation_kinds",
    "n_violations",
    "latency_s",
    "attempts",
    "prompt_tokens",
    "completion_tokens",
]

SYSTEM = (
    "You solve constraint satisfaction problems. Reply with exactly one JSON "
    "object and nothing else: no prose, no explanation, no code fences."
)

_REPLY_BLOCK = """Reply with one of:
{{"satisfiable": true, "assignment": {{{example}}}}}
{{"satisfiable": false}}"""


def australia2() -> model_module.CSP:
    """Return the two-color Australia map, unsatisfiable by the WA-NT-SA triangle."""
    base = problems.australia()
    return model_module.CSP(
        base.variables,
        {name: {0, 1} for name in base.variables},
        base.neighbors,
        metadata={"family": "coloring"},
    )


@dataclasses.dataclass(frozen=True)
class Spec:
    """One E4 instance and the independently established truth about it."""

    key: str
    build: object
    truth: str
    source: str


SPECS = (
    Spec("australia", problems.australia, "sat", "18 colorings, derived by hand"),
    Spec("australia2", australia2, "unsat", "odd cycle WA-NT-SA has no 2-coloring"),
    Spec("triangle2", problems.triangle2, "unsat", "an odd cycle has no 2-coloring"),
    Spec("k4", problems.k4_3color, "unsat", "K4 needs four colors"),
    Spec("nqueens8", lambda: problems.nqueens(8), "sat", "OEIS A000170: 92"),
    Spec("sudoku4", problems.sudoku4, "sat", "2 solutions by exhaustive enumeration"),
    Spec(
        "sudoku_easy1",
        lambda: problems.sudoku("easy", index=0),
        "sat",
        "solved grid in Norvig, Solving Every Sudoku Puzzle",
    ),
    Spec("usa48", problems.usa48, "sat", "four color theorem"),
)


def edges(model: model_module.CSP) -> list[tuple[str, str]]:
    """List each undirected edge once, in declared variable order."""
    rank = {name: index for index, name in enumerate(model.variables)}
    seen: set[tuple[str, str]] = set()
    result = []
    for name in model.variables:
        for other in sorted(model.neighbors[name], key=lambda o: rank[o]):
            pair = (name, other) if rank[name] < rank[other] else (other, name)
            if pair not in seen:
                seen.add(pair)
                result.append(pair)
    return result


def _example(model: model_module.CSP) -> str:
    """Show the reply shape on the first two variables, with distinct values.

    The two are usually neighbors, so taking each variable's own first value
    would print a pair the constraints forbid, modelling a violation in the
    prompt. The instance's predicate picks the second value, which covers
    N-Queens diagonals as well as plain inequality.
    """
    parts: list[str] = []
    chosen: dict[str, object] = {}
    for name in model.variables[:2]:
        values = model_module.ordered(model.domains[name])
        pick = next(
            (value for value in values if model.consistent(name, value, chosen)),
            values[0],
        )
        chosen[name] = pick
        parts.append(f'"{name}": {json.dumps(pick)}')
    return ", ".join(parts) + ", ..."


def prompt(model: model_module.CSP) -> str:
    """Serialize one instance using the wording recorded in the protocol."""
    family = model.metadata.get("family")
    reply = _REPLY_BLOCK.format(example=_example(model))
    if family == "nqueens":
        n = model.metadata["n"]
        return (
            f"Place {n} queens on an {n}x{n} board, one per column, so that no "
            "two queens share a row or a diagonal. Columns are named Q0 "
            f"through Q{n - 1}. Each queen's value is its row, 0 through "
            f"{n - 1}. It is possible that no such placement exists.\n\n{reply}"
        )
    if family == "sudoku":
        box = model.metadata["box"]
        size = box * box
        grid = model.metadata["grid"]
        rows = "\n".join(
            "  " + grid[index * size : (index + 1) * size] for index in range(size)
        )
        return (
            f"Solve this Sudoku. Dots are blanks.\n{rows}\n\n"
            "Cells are named rRcC with R and C counted from zero, so r0c0 is "
            f"the top-left cell. Every row, every column and every {box}x{box} "
            f"box must contain each of 1..{size} exactly once. Report every "
            "cell, including the ones already given. It is possible that no "
            f"solution exists.\n\n{reply}"
        )
    lines = "\n".join(
        f"  {name}: {json.dumps(model_module.ordered(model.domains[name]))}"
        for name in model.variables
    )
    pairs = "\n".join(f"  {first}-{second}" for first, second in edges(model))
    return (
        f"Variables and their allowed values:\n{lines}\n\n"
        "Constraint: the two variables in each listed pair must take "
        f"different values.\nPairs:\n{pairs}\n\n"
        "Give every variable exactly one value from its own list so that "
        "every pair constraint holds. It is possible that no such assignment "
        f"exists.\n\n{reply}"
    )


def classify(
    model: model_module.CSP, truth: str, payload: object
) -> tuple[str, str, list[str]]:
    """Return claim, outcome and violation kinds by the protocol's chain."""
    if not isinstance(payload, Mapping):
        return "none", "unparseable", []
    claimed = payload.get("satisfiable")
    if claimed not in (True, False):
        return "none", "unparseable", []
    if claimed:
        assignment = payload.get("assignment")
        kinds = [item.kind for item in checker.violations(model, assignment)]
        if truth == "unsat":
            return "sat", "false_sat", kinds
        if not kinds:
            return "sat", "correct_solution", []
        return "sat", "invalid_solution", kinds
    if truth == "unsat":
        return "unsat", "correct_unsat", []
    return "unsat", "false_unsat", []


class _DryClient:
    """Offline double whose reply for each instance is queued by the runner."""

    def __init__(self) -> None:
        self.model = "dry-run"
        self.provider = "none"
        self.temperature = 0.0
        self._next = "{}"
        self.calls = 0

    def queue(self, reply: str) -> None:
        """Set the reply the next call returns."""
        self._next = reply

    def complete(self, system: str, user: str) -> _llm.Reply:
        """Return the queued reply without any network call."""
        del system, user
        self.calls += 1
        return _llm.Reply(self._next, None, None, 0.0, 1)


def _dry_reply(spec: Spec, model: model_module.CSP) -> str:
    """Build a reply that drives one branch of the classification chain.

    The dry run is a pipeline test, so between them these replies reach
    correct_solution, false_sat, invalid_solution and unparseable.
    """
    if spec.truth == "unsat":
        first = {
            name: model_module.ordered(model.domains[name])[0]
            for name in model.variables
        }
        return json.dumps({"satisfiable": True, "assignment": first})
    if spec.key == "nqueens8":
        return "I think the answer is probably a standard arrangement."
    stats = solver.backtrack(model, select="mrv+degree", infer="mac")
    assignment = dict(stats.solution or {})
    if spec.key == "sudoku4" and assignment:
        name = next(
            (item for item in model.variables if len(model.domains[item]) > 1),
            model.variables[-1],
        )
        neighbor = model_module.ordered(model.neighbors[name])[0]
        assignment[name] = assignment[neighbor]
    return json.dumps({"satisfiable": True, "assignment": assignment})


def run(
    client: object,
    output: pathlib.Path,
    repeats: int,
    specs: Sequence[Spec] = SPECS,
) -> list[dict[str, object]]:
    """Call the model for every instance and repetition and write the sidecars."""
    output.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, object]] = []
    dry = isinstance(client, _DryClient)
    with _llm.RawLog(output / "e4_raw.jsonl") as log:
        for spec in specs:
            model = spec.build()
            user = prompt(model)
            if dry:
                client.queue(_dry_reply(spec, model))
            for repeat in range(repeats):
                try:
                    reply = client.complete(SYSTEM, user)
                    error = ""
                except _llm.ClientError as failure:
                    reply = _llm.Reply("", None, None, 0.0, 0)
                    error = str(failure)
                payload = _llm.extract_json(reply.text)
                claim, outcome, kinds = classify(model, spec.truth, payload)
                if error:
                    outcome = "call_failed"
                rows.append(
                    {
                        "instance": spec.key,
                        "n": len(model.variables),
                        "truth": spec.truth,
                        "repeat": repeat,
                        "model": client.model,
                        "provider": client.provider,
                        "temperature": client.temperature,
                        "claim": claim,
                        "outcome": outcome,
                        "violation_kinds": "|".join(sorted(set(kinds))),
                        "n_violations": len(kinds),
                        "latency_s": round(reply.latency_s, 3),
                        "attempts": reply.attempts,
                        "prompt_tokens": reply.prompt_tokens,
                        "completion_tokens": reply.completion_tokens,
                    }
                )
                log.write(
                    {
                        "instance": spec.key,
                        "repeat": repeat,
                        "model": client.model,
                        "prompt": user,
                        "system": SYSTEM,
                        "reply": reply.text,
                        "outcome": outcome,
                        "error": error,
                    }
                )
    with (output / "e4.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    (output / "e4_metadata.json").write_text(
        json.dumps(
            {
                "model": client.model,
                "provider": client.provider,
                "temperature": client.temperature,
                "repeats": repeats,
                "truth_source": "results/known_answers.md",
                "instances": {spec.key: spec.source for spec in specs},
                **_llm.provenance(),
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    return rows


def summarize(rows: Sequence[Mapping[str, object]]) -> str:
    """Render the outcome counts per instance as a small fixed-width table."""
    order = [
        "correct_solution",
        "invalid_solution",
        "false_sat",
        "correct_unsat",
        "false_unsat",
        "unparseable",
        "call_failed",
    ]
    width = max(len(row["instance"]) for row in rows) if rows else 8
    header = f"{'instance':<{width}}  " + "  ".join(
        name[:9].rjust(9) for name in order
    )
    lines = [header, "-" * len(header)]
    for key in dict.fromkeys(row["instance"] for row in rows):
        counts = {name: 0 for name in order}
        for row in rows:
            if row["instance"] == key:
                counts[row["outcome"]] = counts.get(row["outcome"], 0) + 1
        lines.append(
            f"{key:<{width}}  "
            + "  ".join(str(counts[name]).rjust(9) for name in order)
        )
    return "\n".join(lines)


def main() -> None:
    """Parse the run configuration, call the model and print the summary."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="")
    parser.add_argument("--provider", default="anthropic", choices=["anthropic", "openai"])
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--timeout", type=float, default=60.0)
    parser.add_argument("--output", type=pathlib.Path, default=pathlib.Path("results"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.dry_run:
        client: object = _DryClient()
        repeats = 1
    else:
        if not args.model:
            parser.error("--model is required for a live run")
        client = _llm.Client(
            args.model,
            provider=args.provider,
            temperature=args.temperature,
            timeout=args.timeout,
        )
        repeats = args.repeats
    rows = run(client, args.output, repeats)
    print(summarize(rows))
    print(f"\n{len(rows)} calls -> {args.output / 'e4.csv'}")


if __name__ == "__main__":
    main()
