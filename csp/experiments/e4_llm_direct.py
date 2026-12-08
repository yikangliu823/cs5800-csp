"""E4: does a language model answering alone produce verifiable assignments?

The model is asked to solve each instance outright. C's checker decides every
outcome; the model's own confidence is never consulted. Ground truth for which
instances are satisfiable comes from results/known_answers.md, established
independently by C from published counts and two external solvers.

The `scale` family asks where this stops working. Its instances are random
3-colorings of 16 to 64 variables, half satisfiable and half not, at the edge
count where the two are equally likely. A satisfiable instance is answered
correctly only by an assignment the checker accepts, so guessing a verdict
cannot score above half.

The `xl` family continues `scale` to 96 and 128 variables, chosen by the same
rule. The `twin` family asks what an "unsatisfiable" verdict is worth. Each
twin is an unsatisfiable `scale` graph without one edge, the first whose
removal makes the graph 3-colorable. A model that says "unsatisfiable" for the
twin as readily as for the original had no proof for the original.

Every reply is stored as it arrives. Running the same command again replays
what is stored and pays only for what is missing, so a run can be interrupted,
or its `--repeats` raised afterwards, without paying twice.

Run:
    python -m csp.experiments.e4_llm_direct --dry-run
    python -m csp.experiments.e4_llm_direct --model <id> --repeats 5
    python -m csp.experiments.e4_llm_direct --verify-truth
    python -m csp.experiments.e4_llm_direct --model <id> --family scale \
        --repeats 1 --workers 6 --max-tokens 16384 --timeout 600 \
        --output results/e4_scale
    python -m csp.experiments.e4_llm_direct --model <id> --family twin \
        --repeats 5 --workers 6 --max-tokens 16384 --timeout 600 \
        --output results/e4_twin
"""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
import concurrent.futures
import csv
import dataclasses
import functools
import itertools
import json
import pathlib
import statistics

from csp import checker
from csp import csp as model_module
from csp import problems
from csp import solver
from csp.experiments import _llm

CSV_FIELDS = [
    "instance",
    "family",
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
    "reasoning_tokens",
    "finish_reason",
]

OUTCOMES = [
    "correct_solution",
    "invalid_solution",
    "false_sat",
    "correct_unsat",
    "false_unsat",
    "no_answer",
    "unparseable",
    "call_failed",
]

SYSTEM = (
    "You solve constraint satisfaction problems. Reply with exactly one JSON "
    "object and nothing else: no prose, no explanation, no code fences."
)

_REPLY_BLOCK = """Reply with one of:
{{"satisfiable": true, "assignment": {{{example}}}}}
{{"satisfiable": false}}"""


def australia2() -> model_module.CSP:
    """Return two-color Australia, unsatisfiable by the WA-NT-SA triangle."""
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
    family: str = "textbook"


_TEXTBOOK = (
    Spec(
        "australia", problems.australia, "sat", "18 colorings, derived by hand"
    ),
    Spec(
        "australia2",
        australia2,
        "unsat",
        "odd cycle WA-NT-SA has no 2-coloring",
    ),
    Spec(
        "triangle2",
        problems.triangle2,
        "unsat",
        "an odd cycle has no 2-coloring",
    ),
    Spec("k4", problems.k4_3color, "unsat", "K4 needs four colors"),
    Spec("nqueens8", lambda: problems.nqueens(8), "sat", "OEIS A000170: 92"),
    Spec(
        "sudoku4",
        problems.sudoku4,
        "sat",
        "2 solutions by exhaustive enumeration",
    ),
    Spec(
        "sudoku_easy1",
        lambda: problems.sudoku("easy", index=0),
        "sat",
        "solved grid in Norvig, Solving Every Sudoku Puzzle",
    ),
    Spec("usa48", problems.usa48, "sat", "four color theorem"),
)

# Ten vertices, seventeen edges, three colors: the density where this generator
# turns over, so satisfiable and unsatisfiable instances are the same size and
# the same density and cannot be told apart by counting edges. Every verdict
# below comes from checker.brute_force_count over all 3^10 = 59049 assignments,
# which is exact and needs no external solver. These graphs are generated, so
# unlike the textbook set they cannot have been memorised.
_RANDOM_TRUTH = (
    (0, "unsat"),
    (2, "unsat"),
    (3, "unsat"),
    (4, "unsat"),
    (1, "sat"),
    (5, "sat"),
    (6, "sat"),
    (8, "sat"),
)

# Unsatisfiable with no local certificate. Every unsatisfiable instance in the
# two arms above contains a (k+1)-clique, which refutes colorability at a glance
# and needs no search: the model spent a median of zero reasoning tokens on all
# of them and was never wrong. These graphs are K4-free and matched in order,
# density and triangle count, so neither verdict can be read off a clique or an
# edge count. Verdicts from checker.brute_force_count over all 3^11 assignments.
_NO_CERTIFICATE = (
    (11, 20, 2, "unsat"),
    (11, 20, 11, "unsat"),
    (11, 20, 39, "unsat"),
    (11, 21, 2, "unsat"),
    (11, 21, 7, "unsat"),
    (11, 20, 1, "sat"),
    (11, 20, 3, "sat"),
    (11, 20, 4, "sat"),
    (11, 21, 4, "sat"),
    (11, 21, 5, "sat"),
    (11, 21, 6, "sat"),
)

# Larger instances of the same kind, to find where answering alone stops
# working. For each size the edge count is the one at which K4-free graphs from
# this generator are satisfiable about half the time (seeds 0-119 scanned), and
# the instances are the three smallest satisfiable seeds and the three smallest
# unsatisfiable seeds at that edge count. Each verdict was reached twice, by a
# DSATUR search written apart from the project solver and by that solver, and
# `--verify-truth` repeats both. Satisfiable witnesses pass C's checker.
_SCALE = (
    (16, 35, 3, "unsat"),
    (16, 35, 7, "unsat"),
    (16, 35, 13, "unsat"),
    (16, 35, 2, "sat"),
    (16, 35, 5, "sat"),
    (16, 35, 10, "sat"),
    (24, 50, 1, "unsat"),
    (24, 50, 4, "unsat"),
    (24, 50, 7, "unsat"),
    (24, 50, 0, "sat"),
    (24, 50, 2, "sat"),
    (24, 50, 3, "sat"),
    (32, 68, 3, "unsat"),
    (32, 68, 9, "unsat"),
    (32, 68, 11, "unsat"),
    (32, 68, 0, "sat"),
    (32, 68, 2, "sat"),
    (32, 68, 4, "sat"),
    (48, 105, 4, "unsat"),
    (48, 105, 5, "unsat"),
    (48, 105, 11, "unsat"),
    (48, 105, 0, "sat"),
    (48, 105, 7, "sat"),
    (48, 105, 8, "sat"),
    (64, 138, 0, "unsat"),
    (64, 138, 4, "unsat"),
    (64, 138, 7, "unsat"),
    (64, 138, 2, "sat"),
    (64, 138, 3, "sat"),
    (64, 138, 5, "sat"),
)

# The same rule at 96 and 128 variables (seeds 0-119 scanned; 62 of 118 K4-free
# graphs satisfiable at 213 edges, 57 of 115 at 286).
_XL = (
    (96, 213, 1, "unsat"),
    (96, 213, 4, "unsat"),
    (96, 213, 5, "unsat"),
    (96, 213, 0, "sat"),
    (96, 213, 2, "sat"),
    (96, 213, 3, "sat"),
    (128, 286, 0, "unsat"),
    (128, 286, 2, "unsat"),
    (128, 286, 3, "unsat"),
    (128, 286, 1, "sat"),
    (128, 286, 9, "sat"),
    (128, 286, 10, "sat"),
)

# Satisfiable twins of the unsatisfiable scale graphs: the graph without one
# edge, the first in listed order whose removal makes it 3-colorable. Thirteen
# of the fifteen graphs have such an edge; sc32_68_s3 and sc48_105_s11 need
# more than one removed and have no twin. A twin differs from a graph the
# model calls unsatisfiable by a single line of the prompt.
_TWINS = (
    (16, 35, 3, ("v9", "v14")),
    (16, 35, 7, ("v0", "v5")),
    (16, 35, 13, ("v2", "v9")),
    (24, 50, 1, ("v0", "v2")),
    (24, 50, 4, ("v2", "v3")),
    (24, 50, 7, ("v1", "v3")),
    (32, 68, 9, ("v0", "v21")),
    (32, 68, 11, ("v0", "v3")),
    (48, 105, 4, ("v4", "v7")),
    (48, 105, 5, ("v7", "v21")),
    (64, 138, 0, ("v3", "v9")),
    (64, 138, 4, ("v8", "v16")),
    (64, 138, 7, ("v2", "v45")),
)

# Families whose graphs come from a seeded generator and whose sizes vary.
GENERATED = ("scale", "xl", "twin")


def twin(
    n: int, m: int, seed: int, dropped: tuple[str, str]
) -> model_module.CSP:
    """Return a scale graph without one of its edges."""
    base = problems.random_graph(n, m, 3, seed=seed)
    kept = [pair for pair in edges(base) if set(pair) != set(dropped)]
    if len(kept) != m - 1:
        raise ValueError(f"{dropped} is not an edge of sc{n}_{m}_s{seed}")
    return problems.graph_coloring(base.variables, kept, 3)


def k4_pair(n: int, m: int, seed: int, variant: str) -> model_module.CSP:
    """Return one member of a minimal pair on a K4-free unsatisfiable graph.

    The three arms differ in order and edge count as well as in whether a K4 is
    present, so the drop in reasoning tokens cannot be pinned on the clique from
    those arms alone. Here the graph is held fixed and one edge is added. The
    `k4` variant adds an edge that completes a 4-clique. The `ctl` variant adds
    an edge that completes none, preferring one that closes two triangles just
    as the clique edge does, so the pair differs in the clique and little else.
    Adding an edge cannot make an unsatisfiable graph satisfiable, so all three
    variants share the same verdict.
    """
    base = problems.random_graph(n, m, 3, seed=seed)
    if variant == "base":
        return base
    names = base.variables

    def shared(first: str, second: str) -> list[str]:
        return [
            name
            for name in names
            if name in base.neighbors[first] and name in base.neighbors[second]
        ]

    def closes(first: str, second: str) -> bool:
        return any(
            other in base.neighbors[name]
            for name, other in itertools.combinations(shared(first, second), 2)
        )

    missing = [
        (first, second)
        for first, second in itertools.combinations(names, 2)
        if second not in base.neighbors[first]
    ]
    if variant == "k4":
        choices = [pair for pair in missing if closes(*pair)]
    else:
        choices = sorted(
            (pair for pair in missing if not closes(*pair)),
            key=lambda pair: -min(len(shared(*pair)), 2),
        )
    if not choices:
        raise ValueError(
            f"no {variant} edge exists for n={n}, m={m}, seed={seed}"
        )
    return problems.graph_coloring(names, edges(base) + [choices[0]], 3)


_PAIR_BASES = tuple(
    (n, m, seed) for n, m, seed, truth in _NO_CERTIFICATE if truth == "unsat"
)

SPECS = (
    _TEXTBOOK
    + tuple(
        Spec(
            f"rand10_17_s{seed}",
            functools.partial(problems.random_graph, 10, 17, 3, seed=seed),
            truth,
            "exhaustive enumeration of all 3^10 assignments by "
            "checker.brute_force_count",
            family="random",
        )
        for seed, truth in _RANDOM_TRUTH
    )
    + tuple(
        Spec(
            f"nc{n}_{m}_s{seed}",
            functools.partial(problems.random_graph, n, m, 3, seed=seed),
            truth,
            "K4-free; exhaustive enumeration of all 3^11 assignments",
            family="nocert",
        )
        for n, m, seed, truth in _NO_CERTIFICATE
    )
    + tuple(
        Spec(
            f"kp{n}_{m}_s{seed}_{variant}",
            functools.partial(k4_pair, n, m, seed, variant),
            "unsat",
            "edge superset of a graph proved unsatisfiable by exhaustive "
            "enumeration",
            family="k4pair",
        )
        for n, m, seed in _PAIR_BASES
        for variant in ("base", "k4", "ctl")
    )
    + tuple(
        Spec(
            f"sc{n}_{m}_s{seed}",
            functools.partial(problems.random_graph, n, m, 3, seed=seed),
            truth,
            "K4-free, at the edge count where half are satisfiable; verdict "
            "from an independent DSATUR search and the project solver, which "
            "agree",
            family="scale",
        )
        for n, m, seed, truth in _SCALE
    )
    + tuple(
        Spec(
            f"xl{n}_{m}_s{seed}",
            functools.partial(problems.random_graph, n, m, 3, seed=seed),
            truth,
            "K4-free, at the edge count where half are satisfiable; verdict "
            "from an independent DSATUR search and the project solver, which "
            "agree",
            family="xl",
        )
        for n, m, seed, truth in _XL
    )
    + tuple(
        Spec(
            f"tw{n}_{m - 1}_s{seed}",
            functools.partial(twin, n, m, seed, dropped),
            "sat",
            "an unsatisfiable scale graph without one edge; verdict from an "
            "independent DSATUR search and the project solver, which agree",
            family="twin",
        )
        for n, m, seed, dropped in _TWINS
    )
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
            (
                value
                for value in values
                if model.consistent(name, value, chosen)
            ),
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
        # The stored grids write a blank as 0. The prompt promises dots, and a
        # 0 read as a given digit would make the puzzle unsatisfiable.
        grid = model.metadata["grid"].replace("0", ".")
        rows = "\n".join(
            "  " + grid[index * size : (index + 1) * size]
            for index in range(size)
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


def independent_verdict(
    model: model_module.CSP, node_limit: int = 2_000_000
) -> tuple[str, dict[str, object] | None]:
    """Decide a coloring instance by a search sharing no code with the solver.

    DSATUR: color next the variable with the fewest values still allowed,
    breaking ties toward the higher degree, and try its values in order.
    Agreement between this and csp.solver is evidence about both.
    """
    if model.metadata.get("family") != "coloring":
        raise ValueError("independent_verdict handles coloring instances only")
    names = model.variables
    assignment: dict[str, object] = {}
    nodes = 0

    def allowed(name: str) -> list[object]:
        taken = {
            assignment[other]
            for other in model.neighbors[name]
            if other in assignment
        }
        return [
            value
            for value in model_module.ordered(model.domains[name])
            if value not in taken
        ]

    def solve() -> bool:
        nonlocal nodes
        nodes += 1
        if nodes > node_limit:
            raise RuntimeError("independent search exceeded its node limit")
        if len(assignment) == len(names):
            return True
        best, best_key, best_values = "", None, []
        for name in names:
            if name in assignment:
                continue
            values = allowed(name)
            key = (len(values), -len(model.neighbors[name]))
            if best_key is None or key < best_key:
                best, best_key, best_values = name, key, values
        for value in best_values:
            assignment[best] = value
            if solve():
                return True
            del assignment[best]
        return False

    return ("sat", dict(assignment)) if solve() else ("unsat", None)


def verify_truth(specs: Sequence[Spec]) -> list[str]:
    """Re-establish each coloring verdict two ways and list the failures."""
    problems_found: list[str] = []
    print(
        f"{'instance':<18}{'recorded':>9}{'independent':>13}{'solver':>9}"
        "  witnesses"
    )
    print("-" * 62)
    for spec in specs:
        model = spec.build()
        if model.metadata.get("family") != "coloring":
            continue
        mine, witness = independent_verdict(model)
        stats = solver.backtrack(
            model, select="mrv+degree", infer="mac", timeout=300
        )
        theirs = (
            "timeout"
            if not stats.complete
            else ("sat" if stats.solved else "unsat")
        )
        notes = ""
        if witness is not None and stats.solved:
            both = checker.verify(model, witness) and checker.verify(
                model, stats.solution
            )
            notes = (
                "both pass the checker"
                if both
                else "A WITNESS FAILS THE CHECKER"
            )
        print(f"{spec.key:<18}{spec.truth:>9}{mine:>13}{theirs:>9}  {notes}")
        if not (mine == theirs == spec.truth) or "FAILS" in notes:
            problems_found.append(spec.key)
    return problems_found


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


def _ask(
    client: object,
    cache: _llm.ReplyCache | None,
    spec: Spec,
    model: model_module.CSP,
    user: str,
    repeat: int,
    dry_reply: str | None,
) -> tuple[dict[str, object], dict[str, object]]:
    """Make one call, or replay a stored one, and classify the reply."""
    error = ""
    source = "live"
    if dry_reply is not None:
        reply = _llm.Reply(dry_reply, None, None, 0.0, 1)
        source = "dry"
    else:
        key = (
            cache.key(SYSTEM, user, f"repeat={repeat}")
            if cache is not None
            else ""
        )
        stored = cache.get(key) if cache is not None else None
        if stored is not None:
            reply = stored
            source = "replay"
        else:
            try:
                reply = client.complete(SYSTEM, user)
            except _llm.ClientError as failure:
                reply = _llm.Reply("", None, None, 0.0, 0)
                error = str(failure)
            else:
                if cache is not None:
                    cache.put(key, reply)
    payload = _llm.extract_json(reply.text)
    claim, outcome, kinds = classify(model, spec.truth, payload)
    if error:
        outcome = "call_failed"
    elif outcome == "unparseable" and _llm.cut_off(reply):
        # The token cap ran out before any answer was written. That is not a
        # wrong answer and is counted apart from one.
        outcome = "no_answer"
    row = {
        "instance": spec.key,
        "family": spec.family,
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
        "reasoning_tokens": reply.reasoning_tokens,
        "finish_reason": reply.finish_reason,
        "_source": source,
    }
    raw = {
        "instance": spec.key,
        "repeat": repeat,
        "model": client.model,
        "prompt": user,
        "system": SYSTEM,
        "reply": reply.text,
        "outcome": outcome,
        "error": error,
        "source": source,
        "finish_reason": reply.finish_reason,
    }
    return row, raw


def run(
    client: object,
    output: pathlib.Path,
    repeats: int,
    specs: Sequence[Spec] = SPECS,
    *,
    cache: _llm.ReplyCache | None = None,
    workers: int = 1,
    verbose: bool = False,
) -> list[dict[str, object]]:
    """Call the model for every instance and repetition and write the sidecars.

    Calls are independent, so they may run side by side. Whatever finished is
    written even if the run is interrupted.
    """
    output.mkdir(parents=True, exist_ok=True)
    dry = isinstance(client, _DryClient)
    tasks = []
    for spec in specs:
        model = spec.build()
        user = prompt(model)
        dry_reply = _dry_reply(spec, model) if dry else None
        for repeat in range(repeats):
            tasks.append((spec, model, user, repeat, dry_reply))
    results: list[dict[str, object] | None] = [None] * len(tasks)
    interrupted = False
    with _llm.RawLog(output / "e4_raw.jsonl") as log:
        pool = concurrent.futures.ThreadPoolExecutor(
            max_workers=max(1, workers)
        )
        futures = {
            pool.submit(_ask, client, cache, *task): index
            for index, task in enumerate(tasks)
        }

        def collect(future: concurrent.futures.Future) -> None:
            row, raw = future.result()
            results[futures[future]] = row
            log.write(raw)

        done = 0
        try:
            for future in concurrent.futures.as_completed(futures):
                collect(future)
                done += 1
                row = results[futures[future]]
                if verbose and row["_source"] == "live":
                    print(
                        f"  {done:>3}/{len(tasks)}  {row['instance']:<16}"
                        f"{row['outcome']:<18}"
                        f"{row['reasoning_tokens'] or 0:>7} reasoning tokens"
                        f"{row['latency_s']:>7.0f}s",
                        flush=True,
                    )
        except KeyboardInterrupt:
            interrupted = True
            for future in futures:
                future.cancel()
            print("\ninterrupted: waiting for the calls in flight, then saving")
        pool.shutdown(wait=True)
        for future, index in futures.items():
            if (
                results[index] is None
                and future.done()
                and not future.cancelled()
            ):
                collect(future)
    rows = [row for row in results if row is not None]
    with (output / "e4.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=CSV_FIELDS, extrasaction="ignore"
        )
        writer.writeheader()
        writer.writerows(rows)
    (output / "e4_metadata.json").write_text(
        json.dumps(
            {
                "model": client.model,
                "provider": client.provider,
                "temperature": client.temperature,
                "effort": getattr(client, "effort", None),
                "max_tokens": getattr(client, "max_tokens", None),
                "restricted": getattr(client, "restricted", None),
                "repeats": repeats,
                "workers": workers,
                "interrupted": interrupted,
                "calls_planned": len(tasks),
                "calls_recorded": len(rows),
                "calls_replayed": sum(
                    1 for row in rows if row["_source"] == "replay"
                ),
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
    order = OUTCOMES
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


def summarize_scale(rows: Sequence[Mapping[str, object]]) -> str:
    """Accuracy by instance size for the families of generated graphs."""
    mine = [row for row in rows if row["family"] in GENERATED]
    header = (
        f"{'variables':>9}{'sat: valid answer':>20}{'unsat: said unsat':>20}"
        f"{'wrong':>8}{'no answer':>11}{'reasoning tokens':>18}"
    )
    lines = [header, "-" * len(header)]
    for n in sorted({int(row["n"]) for row in mine}):
        group = [row for row in mine if int(row["n"]) == n]
        sat = [row for row in group if row["truth"] == "sat"]
        unsat = [row for row in group if row["truth"] == "unsat"]
        valid = sum(1 for row in sat if row["outcome"] == "correct_solution")
        right = sum(1 for row in unsat if row["outcome"] == "correct_unsat")
        silent = sum(
            1 for row in group if row["outcome"] in ("no_answer", "call_failed")
        )
        tokens = [
            int(row["reasoning_tokens"])
            for row in group
            if row["reasoning_tokens"] not in ("", None)
        ]
        lines.append(
            f"{n:>9}{f'{valid}/{len(sat)}':>20}{f'{right}/{len(unsat)}':>20}"
            f"{len(group) - valid - right - silent:>8}{silent:>11}"
            f"{(f'{statistics.median(tokens):.0f}' if tokens else '-'):>18}"
        )
    lines += [
        "",
        "sat: valid answer = an assignment C's checker accepts",
        "wrong     = invalid assignment, or the wrong verdict",
        "no answer = the token cap ran out first, or the call failed",
        "reasoning tokens = median per call",
    ]
    return "\n".join(lines)


def main() -> None:
    """Parse the run configuration, call the model and print the summary."""
    parser = argparse.ArgumentParser(description=__doc__)
    _llm.add_client_arguments(parser)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument(
        "--family",
        default="",
        help=(
            "Run only this arm: textbook, random, nocert, k4pair, scale, xl "
            "or twin. Default: every arm except the last three."
        ),
    )
    parser.add_argument(
        "--workers", type=int, default=1, help="Calls made side by side."
    )
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="Ignore replies an earlier run stored in this output directory.",
    )
    parser.add_argument(
        "--output", type=pathlib.Path, default=pathlib.Path("results")
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--verify-truth",
        action="store_true",
        help="Re-establish every coloring verdict two ways and exit.",
    )
    args = parser.parse_args()
    if args.family:
        specs = tuple(spec for spec in SPECS if spec.family == args.family)
        if not specs:
            parser.error(f"no instances in family {args.family!r}")
    else:
        # The generated arms are large and were added later, so the default
        # run stays the one the earlier results came from.
        specs = tuple(spec for spec in SPECS if spec.family not in GENERATED)
    if args.verify_truth:
        failed = verify_truth(SPECS if not args.family else specs)
        if failed:
            raise SystemExit(f"verdicts not confirmed: {', '.join(failed)}")
        print("every coloring verdict confirmed by both methods")
        return
    if any(spec.family in GENERATED for spec in specs):
        # These graphs come from a seeded generator. Confirm that this Python
        # builds the graphs the recorded verdicts belong to before paying.
        failed = verify_truth(
            tuple(spec for spec in specs if spec.family in GENERATED)
        )
        if failed:
            raise SystemExit(
                f"verdicts not confirmed, nothing was sent: {', '.join(failed)}"
            )
        print()
    cache = None
    if args.dry_run:
        client: object = _DryClient()
        repeats = 1
    else:
        if args.provider != "claude-code" and not args.model:
            parser.error("--model is required for a live run")
        client = _llm.build_client(args)
        repeats = args.repeats
        cache = _llm.ReplyCache(
            args.output / "e4_cache.jsonl", client, fresh=args.fresh
        )
        if len(cache):
            print(
                f"{len(cache)} stored replies found in {cache.path}; matching "
                "calls are replayed at no cost (--fresh ignores them)"
            )
    try:
        rows = run(
            client,
            args.output,
            repeats,
            specs,
            cache=cache,
            workers=args.workers,
            verbose=not args.dry_run,
        )
    finally:
        if cache is not None:
            cache.close()
    print()
    print(summarize(rows))
    if any(row["family"] in GENERATED for row in rows):
        print()
        print(summarize_scale(rows))
    live = [row for row in rows if row["_source"] == "live"]
    if live:
        print(
            f"\nthis run: {len(live)} paid calls, "
            f"{sum(row['prompt_tokens'] or 0 for row in live)} input tokens, "
            f"{sum(row['completion_tokens'] or 0 for row in live)} output "
            f"tokens ({len(rows) - len(live)} replayed at no cost)"
        )
    print(f"\n{len(rows)} calls -> {args.output / 'e4.csv'}")


if __name__ == "__main__":
    main()
