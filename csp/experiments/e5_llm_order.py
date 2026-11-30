"""E5: does a language model, used only as a value heuristic, reduce search cost?

The model never decides correctness. It is installed as the solver's
`value_orderer` callback, so it can reorder the candidate values of the variable
being assigned and nothing else. Any assignment the solver returns is sound
whatever the model proposed, and the only thing the model can change is cost.

The instances are all N-Queens because graph coloring cannot answer the
question. A k-coloring constraint tests equality alone, so the colors are
interchangeable and permuting a variable's value order yields an isomorphic
search tree: measured over sixteen random 3-colorings, static, LCV and five
random seeds returned identical backtrack counts every time. N-Queens rows and
diagonals make values geometrically distinct, so ordering can matter there.
Selection is static for the same reason: MRV already removes most of the
decisions a value heuristic could influence.

Run:
    python -m csp.experiments.e5_llm_order --probe
    python -m csp.experiments.e5_llm_order --dry-run
    python -m csp.experiments.e5_llm_order --model <id> --max-calls 120
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import argparse
import csv
import dataclasses
import json
import pathlib
import statistics

from csp import checker, csp as model_module, problems, solver
from csp.experiments import _llm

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

ORDERER_FIELDS = [
    "instance",
    "condition",
    "model",
    "provider",
    "orderer_calls",
    "orderer_seconds",
    "api_calls",
    "cache_hits",
    "repairs",
    "failures",
    "budget_stops",
    "exhausted_budget",
]

SELECT = "static"
INFER = "fc"
RANDOM_SEEDS = (0, 1, 2, 3, 4)

SYSTEM = (
    "You order candidate values for a backtracking constraint solver. Reply "
    "with exactly one JSON object and nothing else."
)

_FAMILY = {
    "coloring": "Graph coloring. Neighboring variables must take different values.",
    "nqueens": "N-Queens. No two queens may share a row or a diagonal.",
    "sudoku": "Sudoku. Cells in a shared row, column or box must differ.",
}


@dataclasses.dataclass(frozen=True)
class Spec:
    """One E5 instance, kept small because every call is a round trip."""

    key: str
    build: object


SPECS = (
    Spec("nqueens6", lambda: problems.nqueens(6)),
    Spec("nqueens8", lambda: problems.nqueens(8)),
    Spec("nqueens10", lambda: problems.nqueens(10)),
)


def describe(model: model_module.CSP) -> str:
    """Return the one-line family description the prompt opens with."""
    return _FAMILY.get(
        str(model.metadata.get("family")), "A finite constraint satisfaction problem."
    )


def build_prompt(
    model: model_module.CSP,
    var: str,
    assignment: Mapping[str, object],
    domains: Mapping[str, frozenset],
    candidates: Sequence[object],
) -> str:
    """Serialize one ordering decision, showing only what the solver knows."""
    assigned = {
        name: assignment[name] for name in model.variables if name in assignment
    }
    remaining = {
        name: model_module.ordered(domains[name])
        for name in model.variables
        if name not in assignment
    }
    neighbors = [name for name in model.variables if name in model.neighbors[var]]
    return (
        f"Problem: {describe(model)}\n"
        f"Variable to assign: {var}\n"
        f"Its neighbors: {', '.join(neighbors)}\n"
        f"Already assigned: {json.dumps(assigned)}\n"
        "Current domains of unassigned variables: "
        f"{json.dumps(remaining)}\n"
        f"Candidate values for {var}, in canonical order: "
        f"{json.dumps(list(candidates))}\n\n"
        "Order the candidates so that the value most likely to lead to a "
        "complete solution comes first. Return every candidate exactly once, "
        "with no additions and no omissions.\n\n"
        'Reply with: {"order": [...]}'
    )


def repair(candidates: Sequence[object], proposed: object) -> tuple[tuple, bool]:
    """Coerce any reply into a permutation of the candidates.

    Keeps proposed values that are real candidates, in the order given and
    without duplicates, then appends whatever the model omitted in canonical
    order. The second return value records whether anything had to be fixed,
    because the repair rate is a reported result and not a swept-up error.
    """
    ordered: list[object] = []
    if isinstance(proposed, list):
        for value in proposed:
            if value in candidates and value not in ordered:
                ordered.append(value)
    clean = list(ordered)
    for value in candidates:
        if value not in ordered:
            ordered.append(value)
    return tuple(ordered), (
        not isinstance(proposed, list)
        or len(clean) != len(proposed)
        or list(proposed) != list(ordered)
    )


class Orderer:
    """The solver callback: ask the model, repair its reply, count everything."""

    def __init__(
        self,
        client: object,
        model: model_module.CSP,
        instance: str,
        *,
        max_calls: int,
        log: _llm.RawLog | None = None,
    ) -> None:
        self.client = client
        self.model = model
        self.instance = instance
        self.max_calls = max_calls
        self.log = log
        self.cache: dict[tuple, tuple] = {}
        self.orderer_calls = 0
        self.api_calls = 0
        self.cache_hits = 0
        self.repairs = 0
        self.failures = 0
        self.budget_stops = 0

    @property
    def exhausted_budget(self) -> bool:
        """Whether the cap was reached, leaving later calls canonically ordered."""
        return self.budget_stops > 0

    def _key(
        self, var: str, assignment: Mapping[str, object], candidates: Sequence
    ) -> tuple:
        state = tuple(
            (name, assignment[name])
            for name in self.model.variables
            if name in assignment
        )
        return (var, state, tuple(candidates))

    def __call__(
        self,
        var: str,
        assignment: Mapping[str, object],
        domains: Mapping[str, frozenset],
        candidates: Sequence[object],
    ) -> tuple:
        """Return a permutation of candidates, never raising into the solver."""
        self.orderer_calls += 1
        if len(candidates) < 2:
            return tuple(candidates)
        key = self._key(var, assignment, candidates)
        if key in self.cache:
            self.cache_hits += 1
            return self.cache[key]
        if self.api_calls >= self.max_calls:
            self.budget_stops += 1
            return tuple(candidates)
        user = build_prompt(self.model, var, assignment, domains, candidates)
        self.api_calls += 1
        try:
            reply = self.client.complete(SYSTEM, user)
            text = reply.text
        except _llm.ClientError as error:
            self.failures += 1
            text = f"<error> {error}"
        payload = _llm.extract_json(text)
        proposed = payload.get("order") if isinstance(payload, Mapping) else None
        ordered, fixed = repair(candidates, proposed)
        if fixed:
            self.repairs += 1
        if self.log is not None:
            self.log.write(
                {
                    "instance": self.instance,
                    "variable": var,
                    "candidates": list(candidates),
                    "prompt": user,
                    "reply": text,
                    "ordered": list(ordered),
                    "repaired": fixed,
                }
            )
        self.cache[key] = ordered
        return ordered


class CountingOrderer:
    """Offline callback that leaves order alone and counts the decisions."""

    def __init__(self) -> None:
        self.orderer_calls = 0
        self.decisions = 0

    def __call__(
        self,
        var: str,
        assignment: Mapping[str, object],
        domains: Mapping[str, frozenset],
        candidates: Sequence[object],
    ) -> tuple:
        """Count every call, and separately those with a real choice to make."""
        del var, assignment, domains
        self.orderer_calls += 1
        if len(candidates) > 1:
            self.decisions += 1
        return tuple(candidates)


def _row(instance: str, n: int, order: str, seed: int, stats) -> dict[str, object]:
    """Build one measurement row in E1's twelve-column schema."""
    return {
        "instance": instance,
        "n": n,
        "select": SELECT,
        "order": order,
        "infer": INFER,
        "seed": seed,
        "solved": stats.solved,
        "backtracks": stats.backtracks,
        "assignments": stats.assignments,
        "constraint_checks": stats.constraint_checks,
        "values_pruned": stats.values_pruned,
        "seconds": round(stats.seconds, 4),
    }


def probe(specs: Sequence[Spec] = SPECS) -> list[dict[str, object]]:
    """Estimate, with no network call, how many orderings a live run needs."""
    results = []
    for spec in specs:
        model = spec.build()
        counter = CountingOrderer()
        solver.backtrack(
            model,
            select=SELECT,
            order="static",
            infer=INFER,
            value_orderer=counter,
        )
        results.append(
            {
                "instance": spec.key,
                "n": len(model.variables),
                "orderer_calls": counter.orderer_calls,
                "decisions": counter.decisions,
            }
        )
    return results


def run(
    client: object,
    output: pathlib.Path,
    *,
    max_calls: int,
    specs: Sequence[Spec] = SPECS,
) -> tuple[list[dict], list[dict]]:
    """Run four ordering conditions per instance and write both CSVs."""
    output.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, object]] = []
    sidecar: list[dict[str, object]] = []
    disagreements: list[str] = []
    with _llm.RawLog(output / "e5_raw.jsonl") as log:
        for spec in specs:
            model = spec.build()
            n = len(model.variables)
            solved_flags = []
            for order in ("static", "lcv"):
                stats = solver.backtrack(
                    model, select=SELECT, order=order, infer=INFER
                )
                rows.append(_row(spec.key, n, order, 0, stats))
                solved_flags.append(stats.solved)
                _check(model, stats, spec.key, order, disagreements)
            for seed in RANDOM_SEEDS:
                stats = solver.backtrack(
                    model, select=SELECT, order="random", infer=INFER, seed=seed
                )
                rows.append(_row(spec.key, n, "random", seed, stats))
                solved_flags.append(stats.solved)
                _check(model, stats, spec.key, "random", disagreements)
            orderer = Orderer(
                client, model, spec.key, max_calls=max_calls, log=log
            )
            stats = solver.backtrack(
                model,
                select=SELECT,
                order="static",
                infer=INFER,
                value_orderer=orderer,
            )
            rows.append(_row(spec.key, n, "llm", 0, stats))
            solved_flags.append(stats.solved)
            _check(model, stats, spec.key, "llm", disagreements)
            sidecar.append(
                {
                    "instance": spec.key,
                    "condition": "llm",
                    "model": client.model,
                    "provider": client.provider,
                    "orderer_calls": orderer.orderer_calls,
                    "orderer_seconds": round(
                        getattr(stats, "orderer_seconds", 0.0), 3
                    ),
                    "api_calls": orderer.api_calls,
                    "cache_hits": orderer.cache_hits,
                    "repairs": orderer.repairs,
                    "failures": orderer.failures,
                    "budget_stops": orderer.budget_stops,
                    "exhausted_budget": orderer.exhausted_budget,
                }
            )
            if len(set(solved_flags)) != 1:
                disagreements.append(
                    f"{spec.key}: conditions disagree on solvability {solved_flags}"
                )
    _write(output / "e5.csv", CSV_FIELDS, rows)
    _write(output / "e5_orderer.csv", ORDERER_FIELDS, sidecar)
    (output / "e5_metadata.json").write_text(
        json.dumps(
            {
                "model": client.model,
                "provider": client.provider,
                "select": SELECT,
                "infer": INFER,
                "random_seeds": list(RANDOM_SEEDS),
                "max_calls_per_instance": max_calls,
                "order_column_note": (
                    "The llm condition calls the solver with order='static' "
                    "and a value_orderer callback; 'llm' is a condition label, "
                    "not a solver setting."
                ),
                "disagreements": disagreements,
                **_llm.provenance(),
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    if disagreements:
        print("WARNING: " + "; ".join(disagreements))
    return rows, sidecar


def _check(
    model: model_module.CSP,
    stats,
    instance: str,
    order: str,
    sink: list[str],
) -> None:
    """Send every returned solution through C's checker, never the solver's."""
    if stats.solved and not checker.verify(model, stats.solution):
        sink.append(f"{instance}/{order}: checker rejected the returned solution")


def _write(path: pathlib.Path, fields: Sequence[str], rows: Sequence[Mapping]) -> None:
    """Write one CSV with a fixed header."""
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def summarize(rows: Sequence[Mapping], sidecar: Sequence[Mapping]) -> str:
    """Compare backtracks per condition, with median and IQR for random."""
    lines = [
        f"{'instance':<11}{'static':>9}{'lcv':>9}{'random':>16}{'llm':>9}"
        f"{'api':>6}{'cache':>7}{'repair':>8}",
        "-" * 75,
    ]
    for key in dict.fromkeys(row["instance"] for row in rows):
        mine = [row for row in rows if row["instance"] == key]
        pick = {
            order: [r["backtracks"] for r in mine if r["order"] == order]
            for order in ("static", "lcv", "random", "llm")
        }
        values = sorted(pick["random"])
        if len(values) >= 4:
            quartiles = statistics.quantiles(values, n=4)
            spread = f"{statistics.median(values):g} [{quartiles[0]:g},{quartiles[2]:g}]"
        else:
            spread = f"{statistics.median(values):g}" if values else "-"
        side = next((s for s in sidecar if s["instance"] == key), {})
        lines.append(
            f"{key:<11}{pick['static'][0]:>9}{pick['lcv'][0]:>9}{spread:>16}"
            f"{pick['llm'][0]:>9}{side.get('api_calls', 0):>6}"
            f"{side.get('cache_hits', 0):>7}{side.get('repairs', 0):>8}"
        )
    lines.append("")
    lines.append("backtracks per condition; random is median [Q1,Q3] over 5 seeds")
    return "\n".join(lines)


def main() -> None:
    """Probe, dry-run or execute E5, then print the comparison table."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="")
    parser.add_argument(
        "--provider", default="anthropic", choices=["anthropic", "openai"]
    )
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--max-calls", type=int, default=150)
    parser.add_argument(
        "--output", type=pathlib.Path, default=pathlib.Path("results")
    )
    parser.add_argument("--probe", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.probe:
        print(f"{'instance':<11}{'orderer calls':>15}{'real choices':>14}")
        print("-" * 40)
        total = 0
        for row in probe():
            print(f"{row['instance']:<11}{row['orderer_calls']:>15}{row['decisions']:>14}")
            total += row["decisions"]
        print(f"\nupper bound on API calls without caching: {total}")
        return
    if args.dry_run:
        client: object = _llm.StubClient({}, default='{"order": []}')
    else:
        if not args.model:
            parser.error("--model is required for a live run")
        client = _llm.Client(
            args.model,
            provider=args.provider,
            temperature=args.temperature,
            timeout=args.timeout,
            max_tokens=512,
        )
    rows, sidecar = run(client, args.output, max_calls=args.max_calls)
    print(summarize(rows, sidecar))
    print(f"\n{len(rows)} solves -> {args.output / 'e5.csv'}")


if __name__ == "__main__":
    main()
