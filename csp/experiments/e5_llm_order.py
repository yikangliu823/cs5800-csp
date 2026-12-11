"""E5: does a language model, used only to order values, reduce search cost?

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

A model-ordered search is limited to `--max-calls` ordering decisions. If the
limit is reached before a solution is found the search is abandoned, not
finished in some other order, so no row ever mixes two orderings. The
backtracks counted up to that point are reported as a lower bound.

Every reply is stored as it arrives. Running the same command again replays the
stored replies and continues from where the earlier run stopped, so a run that
was interrupted, or whose limit is raised afterwards, is never paid for twice.

`--effort-top` asks at a second, higher effort while the number of variables
still unassigned lies in `--top-band`, and at `--effort` elsewhere. Scoring
the first runs showed that the model's wrong first choices fall in a narrow
band near the top of the tree, where each one costs dozens of calls, and that
a reply which reasons longer there leaves the quick answer more often. If the
higher effort returns no ordering, the decision is put again at the base
effort, so it still gets the model's quick answer and never canonical order.

`--replay-from` copies the replies an earlier run stored, so the new search
repeats that run decision for decision until a reply differs. Together the
two flags turn an earlier search into a controlled comparison: the same
answers everywhere except in the band.

`--spare-dead-ends` leaves out the questions whose answer cannot matter. At a
decision none of whose candidates can reach a solution the search tries every
value and every one fails, so its backtracks and assignments are the same in
any order. Nine decisions in ten of a search on boards of 12 to 20 queens are
of that kind. With the flag they are not put to the model: canonical order is
used, the raw log marks the decision as spared, and the search comes out as
one that asks everywhere would, for about a tenth of the calls. Whether a
candidate can reach a solution is decided by the solver; the model is never
shown it.

Run:
    python -m csp.experiments.e5_llm_order --probe
    python -m csp.experiments.e5_llm_order --dry-run
    python -m csp.experiments.e5_llm_order --model <id> --max-calls 120
    python -m csp.experiments.e5_llm_order --model <id> \\
        --sizes 12,13,14,15,16 --random-seeds 300 --max-calls 60 \\
        --max-tokens 8192 --workers 5 --output results/e5_large
    python -m csp.experiments.e5_llm_order --model <id> \\
        --sizes 12,13,14,15,16 --random-seeds 300 --max-calls 60 \\
        --max-tokens 8192 --effort-top high --top-band 8-10 \\
        --max-tokens-top 16384 --max-top-calls 8 --workers 5 \\
        --replay-from results/e5_large --output results/e5_top_r1
    python -m csp.experiments.e5_llm_order --model <id> \\
        --sizes 12,13,14,15,16,17,18,19,20 --random-seeds 300 \\
        --max-calls 60 --max-tokens 8192 --workers 9 --spare-dead-ends \\
        --output results/e5_rep1
"""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
import concurrent.futures
import csv
import dataclasses
import json
import pathlib
import statistics
import threading

from csp import checker
from csp import csp as model_module
from csp import problems
from csp import solver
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
    "decisions",
    "replayed",
    "truncations",
    "completed",
    "stop_reason",
    "backtracks_lower_bound",
    "prompt_tokens",
    "completion_tokens",
    "reasoning_tokens",
    "model_seconds",
    "top_calls",
    "top_fallbacks",
    "billed_prompt_tokens",
    "billed_completion_tokens",
    "spared",
]

SELECT = "static"
INFER = "fc"
SIZES = (6, 8, 10)
RANDOM_SEEDS = (0, 1, 2, 3, 4)

SYSTEM = (
    "You order candidate values for a backtracking constraint solver. Reply "
    "with exactly one JSON object and nothing else."
)

_FAMILY = {
    "coloring": (
        "Graph coloring. Neighboring variables must take different values."
    ),
    "nqueens": "N-Queens. No two queens may share a row or a diagonal.",
    "sudoku": "Sudoku. Cells in a shared row, column or box must differ.",
}

_PRINT_LOCK = threading.Lock()


def _say(text: str) -> None:
    """Print one whole line even when several searches report at once."""
    with _PRINT_LOCK:
        print(text, flush=True)


@dataclasses.dataclass(frozen=True)
class Spec:
    """One E5 instance, kept small because every call is a round trip."""

    key: str
    build: object


def specs_for(sizes: Sequence[int]) -> tuple[Spec, ...]:
    """Return one N-Queens instance per board size."""
    return tuple(
        Spec(f"nqueens{n}", lambda n=n: problems.nqueens(n)) for n in sizes
    )


SPECS = specs_for(SIZES)


class Stopped(RuntimeError):
    """The model-ordered search was abandoned before it found a solution."""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(detail or reason)
        self.reason = reason
        self.detail = detail


def describe(model: model_module.CSP) -> str:
    """Return the one-line family description the prompt opens with."""
    return _FAMILY.get(
        str(model.metadata.get("family")),
        "A finite constraint satisfaction problem.",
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
    neighbors = [
        name for name in model.variables if name in model.neighbors[var]
    ]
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


def repair(
    candidates: Sequence[object], proposed: object
) -> tuple[tuple, bool]:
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
    """The solver callback: ask the model, repair its reply, count it all."""

    def __init__(
        self,
        client: object,
        model: model_module.CSP,
        instance: str,
        *,
        max_calls: int,
        log: _llm.RawLog | None = None,
        disk: _llm.ReplyCache | None = None,
        stop: threading.Event | None = None,
        verbose: bool = False,
        top_client: object | None = None,
        top_band: tuple[int, int] = (0, 0),
        max_top_calls: int = 0,
        max_output_tokens: int = 0,
        spare: bool = False,
    ) -> None:
        self.client = client
        self.model = model
        self.instance = instance
        self.max_calls = max_calls
        self.log = log
        self.disk = disk
        self.stop = stop
        self.verbose = verbose
        # A second client, asked while the number of unassigned variables
        # lies in `top_band` (an upper end of 0 means no upper end) and fewer
        # than `max_top_calls` decisions have gone to it (0: no such limit).
        # None means one client throughout.
        self.top_client = top_client
        self.top_band = top_band
        self.max_top_calls = max_top_calls
        self.max_output_tokens = max_output_tokens
        # With `spare`, a decision none of whose candidates can reach a
        # solution is not put to the model. Every value there is tried and
        # every one fails, so the search does the same work in any order.
        self.spare = spare
        self.spared = 0
        self._doomed: int | None = None
        self.top_calls = 0
        self.top_fallbacks = 0
        self.cache: dict[tuple, tuple] = {}
        self.orderer_calls = 0
        self.api_calls = 0
        self.cache_hits = 0
        self.repairs = 0
        self.failures = 0
        self.budget_stops = 0
        self.decisions = 0
        self.replayed = 0
        self.truncations = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.reasoning_tokens = 0
        self.model_seconds = 0.0
        # Tokens of the replies paid for in this run. The totals above also
        # count replayed replies, which were paid for when first asked.
        self.billed_prompt_tokens = 0
        self.billed_completion_tokens = 0
        # Variable nodes the search has exhausted so far. The solver's own
        # count is lost when a search is abandoned, so it is rebuilt here from
        # the depth of successive calls, and checked against the solver's
        # whenever a search does finish.
        self.exhausted = 0
        self._depth: int | None = None

    @property
    def exhausted_budget(self) -> bool:
        """Whether the search was abandoned at a decision or token limit."""
        return self.budget_stops > 0

    def _at_top(self, left: int) -> bool:
        """Whether a decision with this many variables left goes to the top."""
        if self.top_client is None:
            return False
        low, high = self.top_band
        if left < low or (high and left > high):
            return False
        return not self.max_top_calls or self.top_calls < self.max_top_calls

    def _ask(self, client: object, user: str) -> tuple[_llm.Reply, str]:
        """Return a stored reply for this client and prompt, or pay for one."""
        try:
            reply, source = fetch(self.disk, self.client, client, user)
        except _llm.ClientError as error:
            self.api_calls += 1
            self.failures += 1
            raise Stopped("call_failed", str(error)) from None
        if source == "live":
            self.api_calls += 1
            self.billed_prompt_tokens += reply.prompt_tokens or 0
            self.billed_completion_tokens += reply.completion_tokens or 0
        else:
            self.replayed += 1
        return reply, source

    def _in_dead_end(
        self,
        var: str,
        assignment: Mapping[str, object],
        domains: Mapping[str, frozenset],
        candidates: Sequence[object],
        depth: int,
    ) -> bool:
        """Whether no candidate of this decision can reach a solution."""
        if self._doomed is not None:
            # A decision below one that was already found to be in a dead
            # end is in the same dead end.
            return True
        if any(
            reaches_solution(self.model, assignment, domains, var, value)
            for value in candidates
        ):
            return False
        self._doomed = depth
        return True

    def _spared(
        self,
        var: str,
        assignment: Mapping[str, object],
        candidates: Sequence[object],
        depth: int,
        key: tuple,
    ) -> tuple:
        """Record a decision inside a dead end and return canonical order."""
        self.spared += 1
        ordered = tuple(candidates)
        if self.log is not None:
            self.log.write(
                {
                    "instance": self.instance,
                    "spared": True,
                    "variable": var,
                    "depth": depth,
                    "assigned": {
                        name: assignment[name]
                        for name in self.model.variables
                        if name in assignment
                    },
                    "candidates": list(candidates),
                    "ordered": list(ordered),
                    "backtracks_so_far": self.exhausted,
                    "queens_left": len(self.model.variables) - depth,
                }
            )
        self.cache[key] = ordered
        return ordered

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
        """Return a permutation of candidates, or abandon the search by raising.

        Raises:
            Stopped: A decision or token limit was reached, a call failed
                after the client's own retries, or the user interrupted the
                run. Falling back to canonical order instead would hide a
                static-order decision inside a row labelled llm.
        """
        self.orderer_calls += 1
        depth = len(assignment)
        if self._depth is not None and depth <= self._depth:
            # The search came back up: every node from the previous call's
            # depth up to this one ran out of values.
            self.exhausted += self._depth - depth + 1
        self._depth = depth
        if self._doomed is not None and depth <= self._doomed:
            # The search has left the dead end it was in.
            self._doomed = None
        if self.stop is not None and self.stop.is_set():
            raise Stopped("interrupted")
        if len(candidates) < 2:
            return tuple(candidates)
        key = self._key(var, assignment, candidates)
        if key in self.cache:
            self.cache_hits += 1
            return self.cache[key]
        if self.spare and self._in_dead_end(
            var, assignment, domains, candidates, depth
        ):
            return self._spared(var, assignment, candidates, depth, key)
        if self.decisions >= self.max_calls:
            self.budget_stops += 1
            raise Stopped("budget")
        if self.max_output_tokens and (
            self.completion_tokens >= self.max_output_tokens
        ):
            self.budget_stops += 1
            raise Stopped("token_budget")
        user = build_prompt(self.model, var, assignment, domains, candidates)
        left = len(self.model.variables) - depth
        at_top = self._at_top(left)
        client = self.top_client if at_top else self.client
        reply, source = self._ask(client, user)
        proposed = proposal(reply)
        spent = [reply]
        fell_back = False
        if at_top:
            self.top_calls += 1
            if not usable(candidates, proposed):
                # The higher effort returned no ordering, usually because the
                # reply was cut off at its token cap. Put the decision again
                # at the base effort, so it still gets the model's quick
                # answer and not canonical order.
                self.top_fallbacks += 1
                fell_back = True
                client = self.client
                reply, again = self._ask(client, user)
                source = "live" if "live" in (source, again) else "replay"
                proposed = proposal(reply)
                spent.append(reply)
        self.decisions += 1
        ordered, fixed = repair(candidates, proposed)
        truncated = proposed is None and _llm.cut_off(reply)
        self.repairs += fixed
        self.truncations += truncated
        for item in spent:
            self.prompt_tokens += item.prompt_tokens or 0
            self.completion_tokens += item.completion_tokens or 0
            self.reasoning_tokens += item.reasoning_tokens or 0
            self.model_seconds += item.latency_s
        effort = getattr(client, "effort", None)
        if self.log is not None:
            self.log.write(
                {
                    "instance": self.instance,
                    "decision": self.decisions,
                    "variable": var,
                    "depth": depth,
                    "assigned": {
                        name: assignment[name]
                        for name in self.model.variables
                        if name in assignment
                    },
                    "candidates": list(candidates),
                    "prompt": user,
                    "reply": reply.text,
                    "ordered": list(ordered),
                    "repaired": fixed,
                    "truncated": truncated,
                    "source": source,
                    "prompt_tokens": reply.prompt_tokens,
                    "completion_tokens": reply.completion_tokens,
                    "reasoning_tokens": reply.reasoning_tokens,
                    "latency_s": round(reply.latency_s, 3),
                    "finish_reason": reply.finish_reason,
                    "backtracks_so_far": self.exhausted,
                    "queens_left": left,
                    "effort": effort,
                    "asked_at_top": at_top,
                    "fell_back": fell_back,
                    "top_completion_tokens": (
                        spent[0].completion_tokens if fell_back else None
                    ),
                    "top_finish_reason": (
                        spent[0].finish_reason if fell_back else None
                    ),
                }
            )
        if self.verbose and source == "live":
            note = (
                "  CUT OFF at the token cap, canonical order used"
                if truncated
                else ""
            )
            if fell_back:
                tried = getattr(self.top_client, "effort", "")
                note += (
                    f"  (no ordering at {tried} after "
                    f"{spent[0].completion_tokens or 0} tokens, asked again)"
                )
            level = f"  [{effort}]" if self.top_client is not None else ""
            reasoning = sum(item.reasoning_tokens or 0 for item in spent)
            seconds = sum(item.latency_s for item in spent)
            _say(
                f"  {self.instance:<10}#{self.decisions:<3} {var:<4}"
                f"{len(candidates):>3} candidates, {ordered[0]:>2} first"
                f"{reasoning:>7} reasoning tokens{seconds:>5.0f}s"
                f"   backtracks so far {self.exhausted}{level}{note}"
            )
        self.cache[key] = ordered
        return ordered


def top_tag(base: object, client: object) -> str:
    """Tag that files another client's replies apart from the base client's.

    A reply store is scoped to the base client. Replies of a second client
    asked about the same prompt carry this tag, so neither stands in for the
    other and both survive in one file.
    """
    if client is base:
        return ""
    return (
        f"top:{getattr(client, 'effort', '')}:"
        f"{getattr(client, 'max_tokens', '')}"
    )


def fetch(
    disk: _llm.ReplyCache | None, base: object, client: object, user: str
) -> tuple[_llm.Reply, str]:
    """Return the stored reply for a client and prompt, or pay for one.

    The second value is "replay" or "live". A failed call raises the
    client's own error and stores nothing.
    """
    key = ""
    if disk is not None:
        key = disk.key(SYSTEM, user, top_tag(base, client))
        stored = disk.get(key)
        if stored is not None:
            return stored, "replay"
    reply = client.complete(SYSTEM, user)
    if disk is not None:
        disk.put(key, reply)
    return reply, "live"


def proposal(reply: _llm.Reply) -> object:
    """Return the ordering a reply proposes, or None if it proposes none."""
    payload = _llm.extract_json(reply.text)
    return payload.get("order") if isinstance(payload, Mapping) else None


def usable(candidates: Sequence[object], proposed: object) -> bool:
    """Whether a proposed ordering names at least one of the candidates."""
    return isinstance(proposed, list) and any(
        value in candidates for value in proposed
    )


def reaches_solution(
    model: model_module.CSP,
    assignment: Mapping[str, object],
    domains: Mapping[str, frozenset],
    var: str,
    value: object,
) -> bool:
    """Whether a solution still exists once `var` takes `value`.

    Decided by the project solver on the same model with every assigned
    variable and `var` fixed. `e5_rescore --self-check` compares the answer
    with an exact counter written apart from the solver, and `e45_audit`
    checks every spared decision again with a search of its own.
    """
    fixed = {**assignment, var: value}
    narrowed = {
        name: {fixed[name]} if name in fixed else set(domains[name])
        for name in model.variables
    }
    reduced = model_module.CSP(
        model.variables,
        narrowed,
        model.neighbors,
        model.constraint,
        dict(model.metadata),
    )
    return solver.backtrack(reduced, select="mrv", infer="fc").solved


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


def _row(
    instance: str, n: int, order: str, seed: int, stats
) -> dict[str, object]:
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


def _model_search(model: model_module.CSP, orderer: Orderer) -> tuple:
    """Run one model-ordered search and say how it ended."""
    try:
        stats = solver.backtrack(
            model,
            select=SELECT,
            order="static",
            infer=INFER,
            value_orderer=orderer,
        )
    except Stopped as stop:
        if stop.reason == "call_failed":
            _say(
                f"  {orderer.instance}: call failed, search abandoned: "
                f"{stop.detail}"
            )
        return None, stop.reason
    if orderer.verbose:
        _say(f"  {orderer.instance}: solved, {stats.backtracks} backtracks")
    return stats, ""


def run(
    client: object,
    output: pathlib.Path,
    *,
    max_calls: int,
    specs: Sequence[Spec] = SPECS,
    random_seeds: Sequence[int] = RANDOM_SEEDS,
    disk: _llm.ReplyCache | None = None,
    workers: int = 1,
    verbose: bool = False,
    top_client: object | None = None,
    top_band: tuple[int, int] = (0, 0),
    max_top_calls: int = 0,
    max_output_tokens: int = 0,
    replayed_from: Sequence[str] = (),
    spare: bool = False,
) -> tuple[list[dict], list[dict]]:
    """Run four ordering conditions per instance and write both CSVs.

    Decisions within one search depend on each other and run in sequence.
    Different instances are independent, so their model-ordered searches may
    run side by side. A model-ordered search that is abandoned contributes no
    row to the measurement CSV; what is known about it goes in the sidecar.
    """
    output.mkdir(parents=True, exist_ok=True)
    disagreements: list[str] = []
    baseline: dict[str, list[dict[str, object]]] = {}
    models: dict[str, model_module.CSP] = {}
    solved: dict[str, list[bool]] = {}
    for spec in specs:
        model = spec.build()
        models[spec.key] = model
        n = len(model.variables)
        baseline[spec.key] = []
        solved[spec.key] = []
        runs = [("static", 0), ("lcv", 0)] + [
            ("random", seed) for seed in random_seeds
        ]
        for order, seed in runs:
            stats = solver.backtrack(
                model, select=SELECT, order=order, infer=INFER, seed=seed
            )
            baseline[spec.key].append(_row(spec.key, n, order, seed, stats))
            solved[spec.key].append(stats.solved)
            _check(model, stats, spec.key, order, disagreements)
    stop = threading.Event()
    interrupted = False
    outcomes: dict[str, tuple] = {}
    with _llm.RawLog(output / "e5_raw.jsonl") as log:
        orderers = {
            spec.key: Orderer(
                client,
                models[spec.key],
                spec.key,
                max_calls=max_calls,
                log=log,
                disk=disk,
                stop=stop,
                verbose=verbose,
                top_client=top_client,
                top_band=top_band,
                max_top_calls=max_top_calls,
                max_output_tokens=max_output_tokens,
                spare=spare,
            )
            for spec in specs
        }
        pool = concurrent.futures.ThreadPoolExecutor(
            max_workers=max(1, workers)
        )
        futures = {
            spec.key: pool.submit(
                _model_search, models[spec.key], orderers[spec.key]
            )
            for spec in specs
        }
        try:
            concurrent.futures.wait(futures.values())
        except KeyboardInterrupt:
            interrupted = True
            stop.set()
            _say("\ninterrupted: waiting for the calls in flight, then saving")
        pool.shutdown(wait=True)
        for key, future in futures.items():
            outcomes[key] = future.result()
    rows: list[dict[str, object]] = []
    sidecar: list[dict[str, object]] = []
    for spec in specs:
        model = models[spec.key]
        n = len(model.variables)
        orderer = orderers[spec.key]
        stats, reason = outcomes[spec.key]
        rows.extend(baseline[spec.key])
        flags = list(solved[spec.key])
        if stats is not None:
            rows.append(_row(spec.key, n, "llm", 0, stats))
            flags.append(stats.solved)
            _check(model, stats, spec.key, "llm", disagreements)
            if orderer.exhausted != stats.backtracks:
                disagreements.append(
                    f"{spec.key}: callback counted {orderer.exhausted} "
                    f"backtracks, solver {stats.backtracks}"
                )
        if len(set(flags)) != 1:
            disagreements.append(
                f"{spec.key}: conditions disagree on solvability {flags}"
            )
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
                "decisions": orderer.decisions,
                "replayed": orderer.replayed,
                "truncations": orderer.truncations,
                "completed": stats is not None,
                "stop_reason": reason,
                "backtracks_lower_bound": (
                    stats.backtracks if stats is not None else orderer.exhausted
                ),
                "prompt_tokens": orderer.prompt_tokens,
                "completion_tokens": orderer.completion_tokens,
                "reasoning_tokens": orderer.reasoning_tokens,
                "model_seconds": round(orderer.model_seconds, 1),
                "top_calls": orderer.top_calls,
                "top_fallbacks": orderer.top_fallbacks,
                "billed_prompt_tokens": orderer.billed_prompt_tokens,
                "billed_completion_tokens": orderer.billed_completion_tokens,
                "spared": orderer.spared,
            }
        )
    _write(output / "e5.csv", CSV_FIELDS, rows)
    _write(output / "e5_orderer.csv", ORDERER_FIELDS, sidecar)
    (output / "e5_metadata.json").write_text(
        json.dumps(
            {
                "model": client.model,
                "provider": client.provider,
                "effort": getattr(client, "effort", None),
                "max_tokens": getattr(client, "max_tokens", None),
                "restricted": getattr(client, "restricted", None),
                "select": SELECT,
                "infer": INFER,
                "instances": [spec.key for spec in specs],
                "random_seeds": list(random_seeds),
                "max_calls_per_instance": max_calls,
                "max_output_tokens_per_instance": max_output_tokens or None,
                "effort_top": getattr(top_client, "effort", None),
                "max_tokens_top": getattr(top_client, "max_tokens", None),
                "top_band": (
                    list(top_band) if top_client is not None else None
                ),
                "max_top_calls_per_instance": (
                    max_top_calls or None if top_client is not None else None
                ),
                "replayed_from": list(replayed_from),
                "spare_dead_ends": spare,
                "spare_note": (
                    "With spare_dead_ends, a decision none of whose "
                    "candidates can reach a solution is not put to the "
                    "model; canonical order is used there and the raw log "
                    "marks it spared. The search does the same work in any "
                    "order at such a decision, so backtracks and "
                    "assignments are those of a search that asks everywhere."
                ),
                "workers": workers,
                "interrupted": interrupted,
                "order_column_note": (
                    "The llm condition calls the solver with order='static' "
                    "and a value_orderer callback; 'llm' is a condition label, "
                    "not a solver setting."
                ),
                "abandoned_note": (
                    "A model-ordered search abandoned at a decision or token "
                    "limit, on a failed call or by the user has no llm row in "
                    "e5.csv. "
                    "e5_orderer.csv gives completed=False, the reason, and the "
                    "backtracks counted so far as a lower bound."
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
        sink.append(
            f"{instance}/{order}: checker rejected the returned solution"
        )


def _write(
    path: pathlib.Path, fields: Sequence[str], rows: Sequence[Mapping]
) -> None:
    """Write one CSV with a fixed header."""
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def _clock(seconds: float) -> str:
    minutes, rest = divmod(int(round(seconds)), 60)
    return f"{minutes}m{rest:02d}s" if minutes else f"{rest}s"


def summarize(rows: Sequence[Mapping], sidecar: Sequence[Mapping]) -> str:
    """Compare backtracks per condition, with median and IQR for random."""
    two = any(int(side.get("top_calls", 0) or 0) for side in sidecar)
    spare = any(int(side.get("spared", 0) or 0) for side in sidecar)
    lines = [
        f"{'instance':<11}{'static':>8}{'lcv':>7}{'random':>18}{'llm':>8}"
        f"{'asked':>7}{'repair':>8}{'cut off':>9}{'tokens':>9}{'llm time':>10}"
        + (f"{'top':>6}{'fell back':>11}" if two else "")
        + (f"{'spared':>8}" if spare else ""),
        "-" * (95 + (17 if two else 0) + (8 if spare else 0)),
    ]
    seeds = 0
    stopped: dict[str, str] = {}
    for key in dict.fromkeys(row["instance"] for row in rows):
        mine = [row for row in rows if row["instance"] == key]
        pick = {
            order: [r["backtracks"] for r in mine if r["order"] == order]
            for order in ("static", "lcv", "random", "llm")
        }
        values = sorted(pick["random"])
        seeds = max(seeds, len(values))
        if len(values) >= 4:
            quartiles = statistics.quantiles(values, n=4)
            spread = (
                f"{statistics.median(values):g} "
                f"[{quartiles[0]:g},{quartiles[2]:g}]"
            )
        else:
            spread = f"{statistics.median(values):g}" if values else "-"
        side = next((s for s in sidecar if s["instance"] == key), {})
        if pick["llm"]:
            llm = str(pick["llm"][0])
        else:
            llm = f">={side.get('backtracks_lower_bound', 0)}*"
            stopped[str(key)] = str(side.get("stop_reason", ""))
        tokens = int(side.get("completion_tokens", 0) or 0)
        lines.append(
            f"{key:<11}{pick['static'][0]:>8}{pick['lcv'][0]:>7}{spread:>18}"
            f"{llm:>8}{side.get('decisions', 0):>7}{side.get('repairs', 0):>8}"
            f"{side.get('truncations', 0):>9}{tokens:>9}"
            f"{_clock(float(side.get('model_seconds', 0) or 0)):>10}"
            + (
                f"{side.get('top_calls', 0):>6}"
                f"{side.get('top_fallbacks', 0):>11}"
                if two
                else ""
            )
            + (f"{side.get('spared', 0):>8}" if spare else "")
        )
    lines.append("")
    lines.append(
        f"backtracks per condition; random is median [Q1,Q3] over {seeds} seeds"
    )
    lines.append(
        "asked = ordering decisions put to the model; "
        "tokens = output tokens of the replies used"
    )
    billed = sum(
        int(side.get("billed_completion_tokens", 0) or 0) for side in sidecar
    )
    replayed = sum(int(side.get("replayed", 0) or 0) for side in sidecar)
    if billed or replayed:
        calls = sum(int(side.get("api_calls", 0) or 0) for side in sidecar)
        lines.append(
            f"billed in this run: {billed} output tokens in {calls} calls; "
            f"{replayed} replies were replayed from store at no cost"
        )
    if two:
        lines.append(
            "top = decisions asked at the higher effort; fell back = of "
            "those, no ordering came back and the base effort was asked"
        )
    if spare:
        lines.append(
            "spared = decisions inside dead ends, where no ordering changes "
            "the search; they were not put to the model"
        )
    explain = {
        "budget": "the decision limit was reached before a solution was found",
        "token_budget": (
            "the output-token budget was used up before a solution was found"
        ),
        "call_failed": "a call failed; run the same command again to continue",
        "interrupted": "interrupted; run the same command again to continue",
    }
    for key, reason in stopped.items():
        lines.append(
            f"* {key}: {explain.get(reason, reason)}. "
            "The count is a lower bound and e5.csv has no llm row for it."
        )
    return "\n".join(lines)


def parse_band(text: str) -> tuple[int, int]:
    """Read "8-10" or "8-" into (8, 10) or (8, 0); 0 means no upper end."""
    low, dash, high = text.strip().partition("-")
    try:
        band = (int(low), int(high) if high.strip() else 0)
    except ValueError:
        band = (0, 0)
    if not dash or band[0] < 1 or (band[1] and band[1] < band[0]):
        raise ValueError(
            f"--top-band takes LOW-HIGH or LOW-, for example 8-10, not {text!r}"
        )
    return band


def add_top_arguments(parser: argparse.ArgumentParser) -> None:
    """Register the flags that describe the second, higher effort."""
    parser.add_argument(
        "--effort-top",
        default="",
        help=(
            "A second reasoning effort, used while the number of unassigned "
            "variables lies in --top-band. Empty: --effort throughout."
        ),
    )
    parser.add_argument(
        "--top-band",
        default="8-",
        help=(
            "Unassigned variables for which --effort-top applies, as LOW-HIGH "
            "(8-10) or LOW- (8 or more)."
        ),
    )
    parser.add_argument(
        "--max-tokens-top",
        type=int,
        default=16384,
        help="Cap on output tokens per call at --effort-top.",
    )


def build_clients(args: argparse.Namespace) -> tuple[object, object | None]:
    """Build the base client and, if --effort-top is set, the second one."""
    client = _llm.build_client(args)
    if not args.effort_top:
        return client, None
    settings = {
        **vars(args),
        "effort": args.effort_top,
        "max_tokens": args.max_tokens_top,
    }
    return client, _llm.build_client(argparse.Namespace(**settings))


def main() -> None:
    """Probe, dry-run or execute E5, then print the comparison table."""
    parser = argparse.ArgumentParser(description=__doc__)
    _llm.add_client_arguments(parser)
    parser.add_argument(
        "--max-calls",
        type=int,
        default=150,
        help="Ordering decisions the model may be asked for, per instance.",
    )
    parser.add_argument(
        "--sizes",
        default=",".join(str(n) for n in SIZES),
        help="Comma-separated N-Queens board sizes.",
    )
    parser.add_argument(
        "--random-seeds",
        type=int,
        default=len(RANDOM_SEEDS),
        help="How many seeds the random-order baseline uses, starting at 0.",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=1,
        help="How many instances are searched side by side.",
    )
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="Ignore replies an earlier run stored in this output directory.",
    )
    add_top_arguments(parser)
    parser.add_argument(
        "--max-top-calls",
        type=int,
        default=0,
        help=(
            "Decisions per instance that may go to --effort-top; later ones "
            "in the band get --effort. 0: no such limit."
        ),
    )
    parser.add_argument(
        "--replay-from",
        nargs="+",
        default=[],
        type=pathlib.Path,
        metavar="DIR",
        help=(
            "Copy the replies stored by earlier runs in these directories, "
            "so this search repeats them until a reply differs. Where two "
            "hold a reply to the same call, the directory named first wins."
        ),
    )
    parser.add_argument(
        "--spare-dead-ends",
        action="store_true",
        help=(
            "Do not put to the model a decision none of whose candidates can "
            "reach a solution. The search tries every value there and every "
            "one fails, so its counts are the same in any order."
        ),
    )
    parser.add_argument(
        "--max-output-tokens",
        type=int,
        default=0,
        help=(
            "Abandon an instance once its calls have used this many output "
            "tokens. 0: no such limit."
        ),
    )
    parser.add_argument(
        "--output", type=pathlib.Path, default=pathlib.Path("results")
    )
    parser.add_argument("--probe", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        sizes = [int(part) for part in args.sizes.split(",") if part.strip()]
    except ValueError:
        parser.error(
            "--sizes takes comma-separated integers, for example 12,14,16"
        )
    if not sizes or min(sizes) < 4:
        parser.error("--sizes needs at least one board of size 4 or more")
    if args.random_seeds < 1 or args.workers < 1 or args.max_calls < 1:
        parser.error(
            "--random-seeds, --workers and --max-calls must be at least 1"
        )
    if args.max_output_tokens < 0 or args.max_top_calls < 0:
        parser.error(
            "--max-output-tokens and --max-top-calls cannot be negative"
        )
    try:
        band = parse_band(args.top_band)
    except ValueError as error:
        parser.error(str(error))
    specs = specs_for(sizes)
    if args.probe:
        print(f"{'instance':<11}{'orderer calls':>15}{'real choices':>14}")
        print("-" * 40)
        total = 0
        for row in probe(specs):
            print(
                f"{row['instance']:<11}{row['orderer_calls']:>15}{row['decisions']:>14}"
            )
            total += row["decisions"]
        print(f"\nordering decisions under canonical order: {total}")
        return
    sources = [directory / "e5_cache.jsonl" for directory in args.replay_from]
    for source in sources:
        if not source.exists():
            parser.error(f"--replay-from: {source} does not exist")
    disk = None
    top_client: object | None = None
    if args.dry_run:
        client: object = _llm.StubClient({}, default='{"order": []}')
        if args.effort_top:
            top_client = _llm.StubClient({}, default='{"order": []}')
        if sources:
            print("dry run: nothing is replayed, --replay-from has no effect")
    else:
        if args.provider != "claude-code" and not args.model:
            parser.error("--model is required for a live run")
        client, top_client = build_clients(args)
        disk = _llm.ReplyCache(
            args.output / "e5_cache.jsonl", client, fresh=args.fresh
        )
        if len(disk):
            print(
                f"{len(disk)} stored replies found in {disk.path}; matching "
                "decisions are replayed at no cost (--fresh ignores them)"
            )
        for source in sources:
            print(f"{disk.adopt(source)} stored replies copied from {source}")
    try:
        rows, sidecar = run(
            client,
            args.output,
            max_calls=args.max_calls,
            specs=specs,
            random_seeds=tuple(range(args.random_seeds)),
            disk=disk,
            workers=args.workers,
            verbose=not args.dry_run,
            top_client=top_client,
            top_band=band,
            max_top_calls=args.max_top_calls,
            max_output_tokens=args.max_output_tokens,
            replayed_from=[str(path) for path in args.replay_from],
            spare=args.spare_dead_ends,
        )
    finally:
        if disk is not None:
            disk.close()
    print()
    print(summarize(rows, sidecar))
    print(f"\n{len(rows)} solves -> {args.output / 'e5.csv'}")


if __name__ == "__main__":
    main()
