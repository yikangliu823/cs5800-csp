"""E5 follow-up: put the decisions that went wrong to the model again.

Scoring the E5 runs located the model's wrong first choices. They fall in a
narrow band near the top of the tree, where 8 to 10 queens are still to place,
and there the model mostly returns LCV's value after little reasoning. This
module takes every distinct risky decision the earlier searches met in that
band and sends the identical prompt at a higher reasoning effort. Nothing else
changes, so a different first choice is an effect of the effort.

No search is run, so the cost is bounded by the number of positions times the
token cap. Replies are stored under the keys a search with the same two
efforts uses. Passing this output directory to `e5_llm_order --replay-from`
lets that search replay them at no cost when it reaches one of these
positions.

Run:
    python -m csp.experiments.e5_reask results/e5_large results/e5_large_r2 \\
        --dry-run
    python -m csp.experiments.e5_reask results/e5_large results/e5_large_r2 \\
        --provider openai --model <id> --max-tokens 8192 \\
        --effort-top high --top-band 8-10 --max-tokens-top 16384 \\
        --workers 5 --output results/e5_reask_high
"""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
import concurrent.futures
import csv
import json
import pathlib

from csp.experiments import _llm
from csp.experiments import e5_llm_order as e5
from csp.experiments import e5_rescore as rescore

CSV_FIELDS = [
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
    "earlier_first",
    "earlier_alive",
    "effort",
    "answered",
    "model_first",
    "model_first_alive",
    "model_picks_lcv",
    "dead_tried",
    "cost_backtracks",
    "cost_decisions",
    "repaired",
    "prompt_tokens",
    "completion_tokens",
    "reasoning_tokens",
    "latency_s",
    "finish_reason",
    "source",
    "error",
]


def ask(
    position: Mapping[str, object],
    client: object,
    top_client: object | None,
    disk: _llm.ReplyCache | None,
) -> dict[str, object]:
    """Put one position to the second client and return its raw-log record.

    With no second client the canonical order stands in for a reply, which is
    what a dry run shows. A reply with no usable ordering is recorded as
    unanswered and is not repaired into canonical order: this is a
    measurement of the model, not a search that has to go on.
    """
    candidates = list(position["candidates"])
    error = ""
    if top_client is None:
        text = json.dumps({"order": candidates})
        reply, source = _llm.Reply(text, None, None, 0.0, 0), "dry"
    else:
        try:
            reply, source = e5.fetch(
                disk, client, top_client, str(position["prompt"])
            )
        except _llm.ClientError as failure:
            reply, source = _llm.Reply("", None, None, 0.0, 0), "failed"
            error = str(failure)[:200]
    proposed = e5.proposal(reply)
    answered = e5.usable(candidates, proposed)
    ordered, fixed = e5.repair(candidates, proposed)
    return {
        "instance": position["instance"],
        "variable": f"Q{position['depth']}",
        "depth": position["depth"],
        "queens_left": position["queens_left"],
        "assigned": position["assigned"],
        "candidates": candidates,
        "prompt": position["prompt"],
        "reply": reply.text,
        "answered": answered,
        "ordered": list(ordered) if answered else None,
        "repaired": fixed if answered else None,
        "truncated": not answered and _llm.cut_off(reply),
        "source": source,
        "prompt_tokens": reply.prompt_tokens,
        "completion_tokens": reply.completion_tokens,
        "reasoning_tokens": reply.reasoning_tokens,
        "latency_s": round(reply.latency_s, 3),
        "finish_reason": reply.finish_reason,
        "effort": getattr(top_client, "effort", None) or "dry run",
        "asked_at_top": True,
        "fell_back": False,
        "error": error,
    }


def run(
    positions: Sequence[Mapping[str, object]],
    client: object,
    top_client: object | None,
    output: pathlib.Path,
    *,
    disk: _llm.ReplyCache | None = None,
    workers: int = 1,
    metadata: Mapping[str, object] | None = None,
    verbose: bool = False,
) -> list[dict[str, object]]:
    """Ask every position, score the answers and write the three files.

    Returns one scored row per position, in the order given. A row without
    `model_first` marks a position the model returned no ordering for.
    """
    output.mkdir(parents=True, exist_ok=True)

    def one(position: Mapping[str, object]) -> dict[str, object]:
        record = ask(position, client, top_client, disk)
        if verbose and record["source"] == "live":
            first = record["ordered"][0] if record["answered"] else "none"
            print(
                f"  {record['instance']:<10}{record['variable']:<4}"
                f"{record['queens_left']:>3} left, {first!s:>4} first"
                f"{record['completion_tokens'] or 0:>7} tokens"
                f"{record['latency_s']:>6.0f}s",
                flush=True,
            )
        return record

    with concurrent.futures.ThreadPoolExecutor(max(1, workers)) as pool:
        records = list(pool.map(one, positions))
    rows = []
    with _llm.RawLog(output / "e5_reask_raw.jsonl") as log:
        for position, record in zip(positions, records, strict=True):
            log.write(record)
            earlier = position["earlier"]
            row = {key: position[key] for key in CSV_FIELDS if key in position}
            row["earlier_first"] = json.dumps(
                [item["model_first"] for item in earlier]
            )
            row["earlier_alive"] = json.dumps(
                [item["model_first_alive"] for item in earlier]
            )
            row.update(
                {key: record[key] for key in CSV_FIELDS if key in record}
            )
            if record["answered"]:
                prefix = json.loads(str(position["prefix"]))
                scored = rescore.score(
                    int(position["n"]),
                    prefix,
                    record["candidates"],
                    record["ordered"],
                )
                row.update(
                    {key: scored[key] for key in CSV_FIELDS if key in scored}
                )
            rows.append(row)
    with (output / "e5_reask.csv").open(
        "w", encoding="utf-8", newline=""
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    (output / "e5_reask_metadata.json").write_text(
        json.dumps(
            {
                **(metadata or {}),
                "positions": len(positions),
                "answered": sum(1 for row in rows if "model_first" in row),
                "note": (
                    "Each position is a risky decision an earlier search met: "
                    "some candidate value can still reach a solution and some "
                    "cannot. The prompt is the one that search sent."
                ),
                **_llm.provenance(),
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    return rows


def main() -> None:
    """Collect the positions, ask them again and print the comparison."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "directories",
        nargs="+",
        type=pathlib.Path,
        help="Output directories of earlier E5 runs.",
    )
    _llm.add_client_arguments(parser)
    e5.add_top_arguments(parser)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="Ignore replies an earlier run stored in this output directory.",
    )
    parser.add_argument(
        "--output", type=pathlib.Path, default=pathlib.Path("results/e5_reask")
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        band = e5.parse_band(args.top_band)
    except ValueError as error:
        parser.error(str(error))
    if args.workers < 1:
        parser.error("--workers must be at least 1")
    positions = rescore.risky_positions(args.directories, band)
    asks = sum(len(position["earlier"]) for position in positions)
    print(
        f"{len(positions)} distinct risky decisions with {args.top_band} "
        f"queens left, asked {asks} times by the earlier searches"
    )
    if not positions:
        # Still write the empty files, so a search that names this directory
        # in --replay-from finds a store and simply replays nothing from it.
        print("nothing to ask: no search met such a decision on its way down")
    client: object = None
    top_client: object | None = None
    disk = None
    if not args.dry_run:
        if not args.effort_top:
            parser.error("--effort-top is required for a live run")
        if args.provider != "claude-code" and not args.model:
            parser.error("--model is required for a live run")
        client, top_client = e5.build_clients(args)
        disk = _llm.ReplyCache(
            args.output / "e5_cache.jsonl", client, fresh=args.fresh
        )
        print(
            f"at most {len(positions)} calls of up to {args.max_tokens_top} "
            f"output tokens each; {len(disk)} replies already stored"
        )
    try:
        rows = run(
            positions,
            client,
            top_client,
            args.output,
            disk=disk,
            workers=args.workers,
            metadata={
                "model": getattr(client, "model", None),
                "provider": getattr(client, "provider", None),
                "effort": getattr(client, "effort", None),
                "max_tokens": getattr(client, "max_tokens", None),
                "effort_top": getattr(top_client, "effort", None),
                "max_tokens_top": getattr(top_client, "max_tokens", None),
                "top_band": list(band),
                "sources": [str(path) for path in args.directories],
            },
            verbose=not args.dry_run,
        )
    finally:
        if disk is not None:
            disk.close()
    label = args.effort_top if not args.dry_run else "canonical"
    print()
    print(rescore.summarize_positions(positions, rows, label))
    print(f"\n{len(rows)} positions -> {args.output / 'e5_reask.csv'}")
    if args.dry_run:
        print("dry run: canonical order stood in for the model, nothing sent")


if __name__ == "__main__":
    main()
