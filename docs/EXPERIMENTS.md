# E1 experiment protocol

## Research question

How do incremental heuristic and inference enhancements affect search efficiency
across four finite binary CSP families? C1-C0, C2-C1, C3-C2, C4-C3 and C5-C4 are
conditional comparisons. C4 replaces FC with MAC; this is not a full factorial
study and cannot isolate every interaction.

## Expectations recorded before execution

MRV may expose failure earlier when legal-domain sizes differ. Degree may help
when graph connectivity varies. FC and MAC may trade extra checks for fewer search
failures. LCV may help or hurt overall cost; fewer backtracks need not imply fewer
checks or less elapsed time. None of these is a universal performance guarantee.

## Run

```sh
python -m csp.experiments.e1_ablation --timeout 10 --output results
python -m csp.experiments.e1_ablation --plot-only --output results
```

The default run uses all 84 combinations, seed 0, one repetition and first-solution
mode. Each solve has a 10-second cooperative deadline. A fresh worker process has
an additional 5-second watchdog allowance for startup and cleanup. The two limits
serve different purposes. Errors and hard timeouts have blank unknown counters,
never fabricated zeros. Cooperative timeouts retain partial counters.

The main CSV is compatible with the fixed task-sheet schema. Join e1_status.csv
by instance, select, order, infer and seed before interpreting any row. Check
`complete`, `status` and `validated`; False in `solved` is not proof of no solution.
Stored solutions permit later independent verification by C. The metadata records
runtime, platform, timestamps, source hashes and source revision.

## Plots and limitations

The ablation plot has one panel per instance: no pooling unrelated problem sizes.
Both plots use log(backtracks + 1), with raw counts labeled on bars, so zero is
visible without pretending it is one backtrack. Incomplete runs have no completed
bar or curve value. T marks timeout; gaps in a curve are censored observations.
Partial counters must not be compared to completed costs as if equally observed.

These are deterministic first-solution comparisons, not estimates of random-run
distributions. One run cannot supply meaningful timing uncertainty. If random
seeds or repeated timing trials are added, preserve raw runs and report median
and IQR. Do not calculate an IQR from one observation or replace timeouts with the
limit as if that were the actual solution time.

Sudoku givens are singleton domains but are still assigned by the search; no
hidden preprocessing is performed. The full-queue MAC implementation favors a
simple reproducible reference over optimized propagation. Counters are operational
measures for this implementation, not machine-independent instruction counts.

## Recorded plotting environment

The measured trials used source revision `de85582`. Visual review then refined
only the plotting layout: explicit room for timeout marks and count labels, a
configuration key, and distinct markers for overlapping curves. The original
measurement manifest remains unchanged; e1_plot_metadata.json records the rendered
source hash separately.

This host returned a malformed macOS system-font inventory. Plotting was rerun
from the saved CSV with system-font discovery temporarily disabled, using
Matplotlib's bundled DejaVu Sans font. No solver trial or measurement was changed.
