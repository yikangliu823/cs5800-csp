# Validation record

The measured solver is source revision `de85582`. Its reviewed local suite
passed all 27 tests, including six fixed 9x9 Sudoku uniqueness proofs. A later
plot-only refinement adds a regression for visible categories and labels. The
final local suite passed all 28 tests, including plotting, in 26.230 seconds. The original
bootstrap also passed GitHub's Python 3.11 and 3.13 jobs; the current workflow runs
both versions and continuous Ruff checks.

| Evidence | Observed result |
| --- | --- |
| 8-Queens, all six configurations | 92 solutions each |
| Australia, all six configurations | 18 solutions each |
| Triangle with two colors, all six configurations | 0 solutions each |
| K4 with three colors, all six configurations | 0 solutions each |
| Six fixed Sudoku puzzles, C5 | Exactly 1 solution each |
| Independent 100-model finite-table corpus | All 600 configuration comparisons matched exhaustive enumeration |
| Standalone AC-3 corpus | 100 soundness checks passed |
| Deterministic browser-port fixtures | 30 Python records unchanged across the refactor and hash-seed processes |
| Callback and deadline contracts | All 15 added regression tests passed |
| Worker shutdown | A termination-resistant subprocess was reaped; zero children remained |
| Code style | Ruff lint and format passed; Pylint passed with Google's configuration |

Exact standard-instance counts are stored in `results/known_counts.csv`.
The independent corpus summary is in `results/architecture_validation.json`.
E1 has its own [measured result summary](../results/SUMMARY.md), raw CSV, status
sidecar, saved solutions and source-hash metadata. Completed solutions receive
structural validation outside the search counters.

## Remaining group checks

B must verify the actual JavaScript implementation against the fixtures. D must
run and retain the direct-response and ordering experiments. These checks have
not been claimed on their behalf. C's independent checker, known-answer table
and external solver comparison are recorded in [CHECKER.md](CHECKER.md). The
original course files still need a final wording and deadline check; the group
task sheet was available in full.
