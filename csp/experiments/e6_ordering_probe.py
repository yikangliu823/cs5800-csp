"""E6: what is the model doing when its value ordering is right?

E5 found that the model's ordering solved three N-Queens instances without a
backtrack. Scoring each logged decision against the exact number of solutions
behind every candidate showed more: the whole ranking, not only the first
choice, followed the true solution counts. E6 asks where that agreement comes
from. It measures single ordering decisions whose ground truth is computed
exactly, under interventions that separate recall of published N-Queens
results from computation carried out while answering.

`--big` is a second round. Scoring the first round by queens still to place
showed the model's first choice alive on 73 of 76 risky decisions with at most
eight queens left and on 12 of 19 with nine or more, where chance expects 10.9.
Few solutions behind a decision had looked like the explanation, but up to
n = 12 few solutions and few queens left come together. On n = 14 and n = 16
they come apart, so `--big` draws risky decisions there at every depth.

Run:
    python -m csp.experiments.e6_ordering_probe --self-check
    python -m csp.experiments.e6_ordering_probe --plan
    python -m csp.experiments.e6_ordering_probe --dry-run
    python -m csp.experiments.e6_ordering_probe --provider openai --model <id>
    python -m csp.experiments.e6_ordering_probe --big --provider openai \
        --model <id> --output results/e6_big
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
import random
import statistics

from csp import csp as model_module
from csp import problems
from csp import solver
from csp.experiments import _llm
from csp.experiments import e5_llm_order as e5

CSV_FIELDS = [
    "board",
    "kind",
    "n",
    "seed",
    "depth",
    "bucket",
    "prefix",
    "variable",
    "effort",
    "n_candidates",
    "n_extendable",
    "n_argmax",
    "counts",
    "model_order",
    "parsed",
    "repaired",
    "top1_extendable",
    "top1_argmax",
    "concordance",
    "lcv_top1_extendable",
    "lcv_top1_argmax",
    "static_top1_extendable",
    "static_top1_argmax",
    "prompt_tokens",
    "completion_tokens",
    "reasoning_tokens",
    "latency_s",
    "error",
]

STANDARD_SIZES = (6, 8, 10, 12)
BLOCKED_SIZES = (8, 10, 12)
BLOCKED_SEEDS = (0, 1, 2)
BLOCK_PROBABILITY = 0.2
MAX_DEPTH = 4
KNOWN_TOTALS = {6: 4, 8: 92, 10: 724, 12: 14200}  # OEIS A000170
BIG_SIZES = (14, 16)
BIG_REMAINING = range(5, 13)
BIG_PER_CELL = 5
BIG_SPLIT = 8  # queens left up to which the first round found the model right
BIG_FEW = 5  # solutions behind a decision, the first round's other candidate
BIG_TOTALS = {14: 365596, 16: 14772512}  # OEIS A000170, shown and not recounted

_BLOCKED_NOTE = (
    " Some squares are unavailable: a queen may only use the rows listed "
    "for it."
)


@dataclasses.dataclass(frozen=True)
class Board:
    """An N-Queens board, possibly with squares removed from play."""

    key: str
    kind: str
    n: int
    seed: int
    allowed: tuple[frozenset[int], ...]


@dataclasses.dataclass(frozen=True)
class State:
    """One ordering decision and the exact solution count behind each value."""

    board: Board
    depth: int
    prefix: tuple[int, ...]
    candidates: tuple[int, ...]
    counts: tuple[int, ...]

    @property
    def bucket(self) -> str:
        """Group depths the way the predictions are stated."""
        if self.depth == 0:
            return "root"
        return "mid" if self.depth <= 2 else "deep"


def attacks(column: int, row: int, other_column: int, other_row: int) -> bool:
    """Return whether two queens share a row or a diagonal."""
    return row == other_row or abs(row - other_row) == abs(
        column - other_column
    )


@functools.lru_cache(maxsize=None)
def count_completions(
    n: int, allowed: tuple[frozenset[int], ...], prefix: tuple[int, ...]
) -> int:
    """Count the full placements that extend a consistent prefix, exactly.

    A bitmask search written independently of the project solver, so the
    ground truth for this experiment does not rest on the code under study.
    `--self-check` compares it with published totals and with that solver.
    """
    columns = down = up = 0
    for column, row in enumerate(prefix):
        columns |= 1 << row
        down |= 1 << (row + column)
        up |= 1 << (row - column + n - 1)
    masks = [sum(1 << row for row in allowed[column]) for column in range(n)]

    def search(column: int, columns: int, down: int, up: int) -> int:
        if column == n:
            return 1
        total = 0
        free = masks[column] & ~columns
        while free:
            bit = free & -free
            free ^= bit
            row = bit.bit_length() - 1
            a = 1 << (row + column)
            b = 1 << (row - column + n - 1)
            if down & a or up & b:
                continue
            total += search(column + 1, columns | bit, down | a, up | b)
        return total

    return search(len(prefix), columns, down, up)


def open_rows(
    board: Board, prefix: Sequence[int]
) -> dict[int, tuple[int, ...]]:
    """Rows still open for each unplaced queen after forward checking."""
    return {
        column: tuple(
            row
            for row in sorted(board.allowed[column])
            if not any(
                attacks(column, row, placed, placed_row)
                for placed, placed_row in enumerate(prefix)
            )
        )
        for column in range(len(prefix), board.n)
    }


def standard_board(n: int) -> Board:
    """Return the ordinary board, whose solutions are widely published."""
    return Board(
        f"std{n}",
        "standard",
        n,
        0,
        tuple(frozenset(range(n)) for _ in range(n)),
    )


def blocked_board(n: int, seed: int) -> Board:
    """Return a seeded board with about a fifth of its squares removed.

    Such a board is generated here, so no table of its solutions exists to be
    recalled, while the rules and the name of the problem are unchanged.
    """
    for attempt in range(500):
        rng = random.Random(1_000_003 * n + 1009 * seed + attempt)
        allowed = tuple(
            frozenset(
                row for row in range(n) if rng.random() >= BLOCK_PROBABILITY
            )
            for _ in range(n)
        )
        if min(len(rows) for rows in allowed) < 3:
            continue
        if all(len(rows) == n for rows in allowed):
            continue
        if count_completions(n, allowed, ()) >= 6:
            return Board(f"blk{n}_s{seed}", "blocked", n, seed, allowed)
    raise RuntimeError(f"no blocked board found for n={n}, seed={seed}")


def sample_states(
    board: Board, per_depth: int, rng: random.Random
) -> list[State]:
    """Draw decisions reached through live prefixes, keeping informative ones.

    A state is kept when its candidates differ in solution count, so there is
    a ranking to get right. Prefixes follow the static variable order E5 used.
    """
    states: list[State] = []
    for depth in range(MAX_DEPTH + 1):
        if depth >= board.n - 1:
            break
        seen: set[tuple[int, ...]] = set()
        wanted = 1 if depth == 0 else per_depth
        for _ in range(80):
            if len(seen) >= wanted:
                break
            prefix: list[int] = []
            for column in range(depth):
                live = [
                    row
                    for row in open_rows(board, prefix)[column]
                    if count_completions(board.n, board.allowed, (*prefix, row))
                    > 0
                ]
                if not live:
                    break
                prefix.append(rng.choice(live))
            if len(prefix) != depth or tuple(prefix) in seen:
                continue
            candidates = open_rows(board, prefix)[depth]
            if len(candidates) < 2:
                continue
            counts = tuple(
                count_completions(board.n, board.allowed, (*prefix, row))
                for row in candidates
            )
            if len(set(counts)) < 2:
                continue
            seen.add(tuple(prefix))
            states.append(
                State(board, depth, tuple(prefix), candidates, counts)
            )
    return states


def big_states(n: int, per_cell: int, rng: random.Random) -> list[State]:
    """Risky decisions on a larger ordinary board, by queens still to place.

    Walks random live paths and keeps decisions that have both a dead-end and
    a live candidate, up to `per_cell` for each number of queens still to
    place. With nine or more queens left the quota is filled twice, once with
    decisions that have at most five solutions behind them and once with
    decisions that have more: the first kind is rare there, and it is the kind
    on which "few solutions" and "few queens left" disagree. Only decisions
    whose counts are all exact are kept, so the ranking can be scored.
    """
    from csp.experiments import e5_rescore as rescore  # it imports this module

    board = standard_board(n)
    cells: dict[tuple[int, str], list[State]] = {}
    for remaining in BIG_REMAINING:
        kinds = ("any",) if remaining <= BIG_SPLIT else ("few", "more")
        for kind in kinds:
            cells[(remaining, kind)] = []
    seen: set[tuple[int, ...]] = set()
    idle = 0
    while idle < 150 and not all(
        len(states) >= per_cell for states in cells.values()
    ):
        # Some cells cannot fill: n = 14 has no dead end with 12 queens left.
        # A long run of paths that add nothing ends the search.
        idle += 1
        prefix: list[int] = []
        for depth in range(n - 1):
            remaining = n - depth
            candidates = rescore.open_rows(n, prefix)
            counts = tuple(
                rescore.count_capped(n, (*prefix, row)) for row in candidates
            )
            live = [
                row
                for row, count in zip(candidates, counts, strict=True)
                if count
            ]
            kind = (
                "any"
                if remaining <= BIG_SPLIT
                else ("few" if sum(counts) <= BIG_FEW else "more")
            )
            cell = cells.get((remaining, kind))
            if (
                cell is not None
                and len(cell) < per_cell
                and len(live) < len(candidates)
                and max(counts) < rescore.CAP
                and tuple(prefix) not in seen
            ):
                seen.add(tuple(prefix))
                cell.append(
                    State(board, depth, tuple(prefix), candidates, counts)
                )
                idle = 0
            prefix.append(rng.choice(live))
    return [state for key in sorted(cells) for state in cells[key]]


def plan_big(
    effort: str, per_cell: int
) -> tuple[list[Board], list[tuple[State, str]]]:
    """Build the second round's decisions deterministically, with no call."""
    boards = [standard_board(n) for n in BIG_SIZES]
    tasks: list[tuple[State, str]] = []
    for board in boards:
        rng = random.Random(104_729 * board.n)
        tasks.extend(
            (state, effort) for state in big_states(board.n, per_cell, rng)
        )
    return boards, tasks


def prompt_for(state: State) -> str:
    """Build E5's ordering prompt for this state, as is on standard boards."""
    board = state.board
    base = problems.nqueens(board.n)
    names = base.variables
    assignment = {names[column]: row for column, row in enumerate(state.prefix)}
    domains = {
        names[column]: frozenset(rows)
        for column, rows in open_rows(board, state.prefix).items()
    }
    text = e5.build_prompt(
        base, names[state.depth], assignment, domains, state.candidates
    )
    if board.kind == "blocked":
        text = text.replace("\n", _BLOCKED_NOTE + "\n", 1)
    return text


def lcv_first(state: State) -> int:
    """Return LCV's first choice at this state, ties to the smaller value."""
    rows = open_rows(state.board, state.prefix)
    column = state.depth

    def cost(value: int) -> int:
        return sum(
            1
            for other, values in rows.items()
            if other != column
            for other_row in values
            if attacks(column, value, other, other_row)
        )

    return min(state.candidates, key=lambda value: (cost(value), value))


def concordance(
    order: Sequence[int], counts: Mapping[int, int]
) -> float | None:
    """Agreement between a ranking and the true counts, from -1 to 1.

    Over every pair of candidates whose counts differ: the share ranked in the
    right order minus the share ranked in the wrong order. Pairs with equal
    counts carry no information and are left out. Zero is what chance gives.
    """
    right = wrong = 0
    for first, second in itertools.combinations(range(len(order)), 2):
        a, b = counts[order[first]], counts[order[second]]
        right += a > b
        wrong += a < b
    return (right - wrong) / (right + wrong) if right + wrong else None


def _flags(state: State, value: int) -> tuple[bool, bool]:
    counts = dict(zip(state.candidates, state.counts, strict=True))
    return counts[value] > 0, counts[value] == max(state.counts)


def probe(
    client: object,
    state: State,
    effort: str,
    dry: bool,
    cache: _llm.ReplyCache | None = None,
) -> tuple[dict, dict]:
    """Ask for one ordering and score it against the exact counts."""
    user = prompt_for(state)
    error = ""
    if dry:
        reply = _llm.Reply(
            json.dumps({"order": list(state.candidates)}), None, None, 0.0, 1
        )
    else:
        key = (
            cache.key(e5.SYSTEM, user, f"effort={effort}")
            if cache is not None
            else ""
        )
        stored = cache.get(key) if cache is not None else None
        if stored is not None:
            reply = stored
        else:
            try:
                reply = client.complete(e5.SYSTEM, user)
            except _llm.ClientError as failure:
                reply = _llm.Reply("", None, None, 0.0, 0)
                error = str(failure)[:200]
            else:
                if cache is not None:
                    cache.put(key, reply)
    payload = _llm.extract_json(reply.text)
    proposed = payload.get("order") if isinstance(payload, Mapping) else None
    parsed = isinstance(proposed, list) and bool(proposed) and not error
    if not parsed and not error and _llm.cut_off(reply):
        error = "cut off at the token cap before any answer"
    order, repaired = e5.repair(state.candidates, proposed)
    counts = dict(zip(state.candidates, state.counts, strict=True))
    best = max(state.counts)
    lcv_alive, lcv_best = _flags(state, lcv_first(state))
    static_alive, static_best = _flags(state, state.candidates[0])
    agreement = concordance(order, counts) if parsed else None
    row = {
        "board": state.board.key,
        "kind": state.board.kind,
        "n": state.board.n,
        "seed": state.board.seed,
        "depth": state.depth,
        "bucket": state.bucket,
        "prefix": json.dumps(list(state.prefix)),
        "variable": f"Q{state.depth}",
        "effort": effort,
        "n_candidates": len(state.candidates),
        "n_extendable": sum(1 for count in state.counts if count > 0),
        "n_argmax": sum(1 for count in state.counts if count == best),
        "counts": json.dumps(counts),
        "model_order": json.dumps(list(order)) if parsed else "",
        "parsed": parsed,
        "repaired": repaired if parsed else "",
        "top1_extendable": counts[order[0]] > 0 if parsed else "",
        "top1_argmax": counts[order[0]] == best if parsed else "",
        "concordance": "" if agreement is None else round(agreement, 4),
        "lcv_top1_extendable": lcv_alive,
        "lcv_top1_argmax": lcv_best,
        "static_top1_extendable": static_alive,
        "static_top1_argmax": static_best,
        "prompt_tokens": reply.prompt_tokens,
        "completion_tokens": reply.completion_tokens,
        "reasoning_tokens": reply.reasoning_tokens,
        "latency_s": round(reply.latency_s, 3),
        "error": error,
    }
    raw = {
        "board": state.board.key,
        "prefix": list(state.prefix),
        "effort": effort,
        "prompt": user,
        "reply": reply.text,
        "error": error,
    }
    return row, raw


def plan(
    main_effort: str, dose_efforts: Sequence[str], dose_n: int
) -> tuple[list[Board], list[tuple[State, str]]]:
    """Build every board and decision deterministically, with no model call."""
    boards = [standard_board(n) for n in STANDARD_SIZES] + [
        blocked_board(n, seed) for n in BLOCKED_SIZES for seed in BLOCKED_SEEDS
    ]
    tasks: list[tuple[State, str]] = []
    for board in boards:
        rng = random.Random(
            7919 * board.n + 31 * board.seed + (board.kind == "blocked")
        )
        per_depth = 3 if board.kind == "standard" else 2
        for state in sample_states(board, per_depth, rng):
            tasks.append((state, main_effort))
            if board.n == dose_n:
                tasks.extend((state, effort) for effort in dose_efforts)
    return boards, tasks


def make_client(
    provider: str, model: str, effort: str, timeout: float
) -> object:
    """Construct one backend client at a fixed reasoning effort."""
    if provider == "claude-code":
        return _llm.CliClient(
            model or "claude-opus-5-5",
            effort=effort,
            timeout=max(timeout, 120.0),
        )
    return _llm.Client(
        model,
        provider=provider,
        timeout=timeout,
        max_tokens=8192,
        effort=effort if provider == "openai" else "",
    )


def run(
    tasks: Sequence[tuple[State, str]],
    clients: Mapping[str, object],
    output: pathlib.Path,
    *,
    workers: int,
    dry: bool,
    metadata: Mapping[str, object],
    cache: _llm.ReplyCache | None = None,
) -> list[dict]:
    """Probe every decision, in parallel since decisions are independent."""
    output.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []
    with _llm.RawLog(output / "e6_raw.jsonl") as log:
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [
                pool.submit(
                    probe, clients.get(effort), state, effort, dry, cache
                )
                for state, effort in tasks
            ]
            for done, future in enumerate(
                concurrent.futures.as_completed(futures), start=1
            ):
                row, raw = future.result()
                rows.append(row)
                log.write(raw)
                if not dry and (done % 10 == 0 or done == len(futures)):
                    print(
                        f"  {done}/{len(futures)} decisions scored", flush=True
                    )
    rows.sort(
        key=lambda r: (
            r["kind"],
            r["n"],
            r["board"],
            r["depth"],
            r["prefix"],
            r["effort"],
        )
    )
    with (output / "e6_probe.csv").open(
        "w", encoding="utf-8", newline=""
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    (output / "e6_metadata.json").write_text(
        json.dumps({**metadata, **_llm.provenance()}, indent=2, sort_keys=True)
        + "\n",
        encoding="utf-8",
    )
    return rows


def _rate(values: Sequence[object]) -> str:
    kept = [value for value in values if value != ""]
    if not kept:
        return "   -"
    hits = sum(1 for value in kept if value in (True, "True"))
    return f"{hits / len(kept):4.2f}"


def summarize(rows: Sequence[Mapping[str, object]]) -> str:
    """Tabulate agreement with the true counts by kind, depth and effort."""
    header = (
        f"{'kind':<9}{'depth':<6}{'effort':<8}{'n':>3}"
        f"{'best: model':>13}{'chance':>8}{'lcv':>6}"
        f"{'agree':>7}{'alive: model':>14}{'chance':>8}{'lcv':>6}{'reason':>8}"
    )
    lines = [header, "-" * len(header)]
    keys = sorted(
        {(r["kind"], r["bucket"], r["effort"]) for r in rows},
        key=lambda k: (
            k[0] != "standard",
            ("root", "mid", "deep").index(k[1]),
            k[2],
        ),
    )
    for kind, bucket, effort in keys:
        group = [
            r
            for r in rows
            if (r["kind"], r["bucket"], r["effort"]) == (kind, bucket, effort)
            and r["parsed"] in (True, "True")
        ]
        if not group:
            continue
        chance_best = statistics.mean(
            int(r["n_argmax"]) / int(r["n_candidates"]) for r in group
        )
        agree = [
            float(r["concordance"]) for r in group if r["concordance"] != ""
        ]
        risky = [
            r for r in group if int(r["n_extendable"]) < int(r["n_candidates"])
        ]
        chance_alive = "   -"
        if risky:
            share = statistics.mean(
                int(r["n_extendable"]) / int(r["n_candidates"]) for r in risky
            )
            chance_alive = f"{share:4.2f}"
        tokens = [
            int(r["reasoning_tokens"])
            for r in group
            if r["reasoning_tokens"] not in ("", None)
        ]
        lines.append(
            f"{kind:<9}{bucket:<6}{effort:<8}{len(group):>3}"
            f"{_rate([r['top1_argmax'] for r in group]):>13}{chance_best:>8.2f}"
            f"{_rate([r['lcv_top1_argmax'] for r in group]):>6}"
            f"{(f'{statistics.mean(agree):5.2f}' if agree else '    -'):>7}"
            f"{_rate([r['top1_extendable'] for r in risky]):>14}"
            f"{chance_alive:>8}"
            f"{_rate([r['lcv_top1_extendable'] for r in risky]):>6}"
            f"{(f'{statistics.median(tokens):.0f}' if tokens else '-'):>8}"
        )
    lines += [
        "",
        "best  = first choice is a value with the most solutions behind it",
        "agree = ranking vs true solution counts, -1 to 1, chance 0",
        "alive = first choice can still reach a solution, on decisions where "
        "some value cannot",
        "reason = median reasoning tokens per decision",
    ]
    return "\n".join(lines)


def summarize_remaining(rows: Sequence[Mapping[str, object]]) -> str:
    """Tabulate first-choice quality by queens still to place."""
    header = (
        f"{'queens left':<13}{'decisions':>10}{'alive: model':>14}{'chance':>8}"
        f"{'lcv':>7}{'agree':>7}{'reason':>8}{'no answer':>11}"
    )
    lines = [header, "-" * len(header)]

    def line(label: str, group: Sequence[Mapping[str, object]]) -> str:
        answered = [r for r in group if r["parsed"] in (True, "True")]
        alive = sum(
            1 for r in answered if r["top1_extendable"] in (True, "True")
        )
        lcv = sum(
            1 for r in answered if r["lcv_top1_extendable"] in (True, "True")
        )
        chance = sum(
            int(r["n_extendable"]) / int(r["n_candidates"]) for r in answered
        )
        agree = [
            float(r["concordance"]) for r in answered if r["concordance"] != ""
        ]
        tokens = [
            int(r["reasoning_tokens"])
            for r in answered
            if r["reasoning_tokens"] not in ("", None)
        ]
        return (
            f"{label:<13}{len(group):>10}"
            f"{(f'{alive}/{len(answered)}' if answered else '-'):>14}"
            f"{(f'{chance:.1f}' if answered else '-'):>8}"
            f"{(f'{lcv}/{len(answered)}' if answered else '-'):>7}"
            f"{(f'{statistics.mean(agree):.2f}' if agree else '-'):>7}"
            f"{(f'{statistics.median(tokens):.0f}' if tokens else '-'):>8}"
            f"{len(group) - len(answered):>11}"
        )

    def left(row: Mapping[str, object]) -> int:
        return int(row["n"]) - int(row["depth"])

    for remaining in sorted({left(row) for row in rows}):
        lines.append(
            line(
                str(remaining), [row for row in rows if left(row) == remaining]
            )
        )

    def behind(row: Mapping[str, object]) -> int:
        counts = row["counts"]
        return sum(
            (json.loads(counts) if isinstance(counts, str) else counts).values()
        )

    far = [row for row in rows if left(row) > BIG_SPLIT]
    lines.append("-" * len(header))
    lines.append(
        line(
            f"{BIG_SPLIT} or fewer",
            [row for row in rows if left(row) <= BIG_SPLIT],
        )
    )
    lines.append(line(f"{BIG_SPLIT + 1} or more", far))
    lines.append(
        line("  few sols", [row for row in far if behind(row) <= BIG_FEW])
    )
    lines.append(
        line("  more sols", [row for row in far if behind(row) > BIG_FEW])
    )
    lines += [
        "",
        "every decision here has at least one dead-end candidate",
        f"few sols  = at most {BIG_FEW} solutions behind the decision; "
        "more sols = the rest",
        "alive  = first choice can still reach a solution; "
        "chance = expected under random order",
        "agree  = ranking vs true solution counts, -1 to 1, chance 0",
        "reason = median reasoning tokens per decision",
    ]
    return "\n".join(lines)


def self_check() -> None:
    """Validate the ground-truth counter against OEIS totals and A's solver."""
    for n, expected in KNOWN_TOTALS.items():
        found = count_completions(n, standard_board(n).allowed, ())
        status = "ok" if found == expected else "MISMATCH"
        print(
            f"  standard n={n:<3} counted {found:<6} "
            f"published {expected:<6} {status}"
        )
        if found != expected:
            raise SystemExit("ground-truth counter disagrees with OEIS A000170")
    for n, seed in ((8, 0), (8, 1), (8, 2), (10, 0)):
        board = blocked_board(n, seed)
        base = problems.nqueens(n)
        model = model_module.CSP(
            base.variables,
            {
                name: set(board.allowed[column])
                for column, name in enumerate(base.variables)
            },
            base.neighbors,
            base.constraint,
            base.metadata,
        )
        stats = solver.backtrack(
            model, select="mrv+degree", infer="mac", count_all=True
        )
        mine = count_completions(n, board.allowed, ())
        agree = stats.complete and stats.solution_count == mine
        print(
            f"  {board.key:<10} counter {mine:<5} "
            f"project solver {stats.solution_count:<5}"
            f" {'ok' if agree else 'MISMATCH'}"
        )
        if not agree:
            raise SystemExit(
                "ground-truth counter disagrees with the project solver"
            )
    print("ground truth validated")


def main() -> None:
    """Check, plan, dry-run or execute the probe and print its summary."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="")
    parser.add_argument(
        "--provider",
        default="claude-code",
        choices=["claude-code", "anthropic", "openai"],
    )
    parser.add_argument("--main-effort", default="medium")
    parser.add_argument("--dose-efforts", default="low,high")
    parser.add_argument("--dose-n", type=int, default=10)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--max-calls", type=int, default=400)
    parser.add_argument("--timeout", type=float, default=240.0)
    parser.add_argument(
        "--output", type=pathlib.Path, default=pathlib.Path("results")
    )
    parser.add_argument(
        "--big",
        action="store_true",
        help="Second round: risky decisions on n = 14 and 16 at every depth.",
    )
    parser.add_argument("--per-cell", type=int, default=BIG_PER_CELL)
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="Ignore replies an earlier run stored in this output directory.",
    )
    parser.add_argument("--self-check", action="store_true")
    parser.add_argument("--plan", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.self_check:
        self_check()
        return
    dose = [effort for effort in args.dose_efforts.split(",") if effort]
    if args.big:
        dose = []
        print(
            "drawing decisions and counting the solutions behind each value "
            "exactly: about a minute, no model call yet",
            flush=True,
        )
        boards, tasks = plan_big(args.main_effort, args.per_cell)
    else:
        boards, tasks = plan(args.main_effort, dose, args.dose_n)
    if args.plan or args.dry_run:
        print(
            f"{'board':<11}{'kind':<10}{'n':>3}{'solutions':>11}{'decisions':>11}"
        )
        print("-" * 46)
        for board in boards:
            mine = [
                state
                for state, effort in tasks
                if state.board == board and effort == args.main_effort
            ]
            total = BIG_TOTALS.get(board.n) if args.big else None
            if total is None:
                total = count_completions(board.n, board.allowed, ())
            print(
                f"{board.key:<11}{board.kind:<10}{board.n:>3}"
                f"{total:>11}{len(mine):>11}"
            )
        by_effort: dict[str, int] = {}
        for _, effort in tasks:
            by_effort[effort] = by_effort.get(effort, 0) + 1
        print(f"\ncalls by effort: {by_effort}   total {len(tasks)}")
        if args.plan:
            return
    if len(tasks) > args.max_calls:
        parser.error(f"{len(tasks)} calls exceed --max-calls {args.max_calls}")
    clients: dict[str, object] = {}
    cache = None
    if not args.dry_run:
        if args.provider != "claude-code" and not args.model:
            parser.error("--model is required for a live run")
        for effort in {effort for _, effort in tasks}:
            clients[effort] = make_client(
                args.provider, args.model, effort, args.timeout
            )
        # One store for the run: the effort is part of each key, so replies at
        # different efforts never stand in for one another.
        cache = _llm.ReplyCache(
            args.output / "e6_cache.jsonl",
            clients[args.main_effort],
            fresh=args.fresh,
        )
        if len(cache):
            print(
                f"{len(cache)} stored replies found in {cache.path}; matching "
                "decisions are replayed at no cost (--fresh ignores them)"
            )
    rows = run(
        tasks,
        clients,
        args.output,
        workers=args.workers,
        dry=args.dry_run,
        cache=cache,
        metadata={
            "model": args.model
            or ("dry-run" if args.dry_run else "claude-opus-5-5"),
            "provider": "none" if args.dry_run else args.provider,
            "main_effort": args.main_effort,
            "dose_efforts": dose,
            "dose_n": args.dose_n,
            "block_probability": BLOCK_PROBABILITY,
            "max_depth": MAX_DEPTH,
            "round": "big" if args.big else "first",
        },
    )
    if cache is not None:
        cache.close()
    print()
    print(summarize_remaining(rows) if args.big else summarize(rows))
    print(f"\n{len(rows)} decisions -> {args.output / 'e6_probe.csv'}")


if __name__ == "__main__":
    main()
