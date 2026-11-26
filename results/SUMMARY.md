# E1 measured results

The recorded run contains 84 trials: 77 solved, 7 timed out, 0 proved unsatisfiable, and 0 errors. Every returned solution passed structural validation. These results are from one deterministic first-solution run per combination, with seed 0 and a 10-second solver limit.

Source revision: `de85582044751e74cc4ae4e92dee12854cba2179`. Full source hashes and execution environment are in e1_metadata.json. C's independent verification remains a separate integration step.

## Completion by configuration

| Configuration | Solved | Timeout |
| --- | ---: | ---: |
| C0 | 7 | 7 |
| C1 | 14 | 0 |
| C2 | 14 | 0 |
| C3 | 14 | 0 |
| C4 | 14 | 0 |
| C5 | 14 | 0 |

## Eight queens

All rows below refer to the same 8-Queens instance and first-solution objective. Counts include heuristic work as defined in the API contract.

| Configuration | Backtracks | Assignments | Checks | Pruned | Status |
| --- | ---: | ---: | ---: | ---: | --- |
| C0 | 105 | 876 | 876 | 0 | solved |
| C1 | 67 | 572 | 2628 | 0 | solved |
| C2 | 67 | 572 | 2628 | 0 | solved |
| C3 | 44 | 75 | 1385 | 291 | solved |
| C4 | 2 | 20 | 4434 | 222 | solved |
| C5 | 1 | 14 | 3962 | 117 | solved |

## Incomplete trials

Timeouts are censored observations. Partial counters in the CSV are lower bounds, not completed solution costs. A timeout does not prove that a problem is unsatisfiable.

- C0: nqueens_30, sudoku_easy_1, sudoku_easy_2, sudoku_easy_3, sudoku_hard_1, sudoku_hard_2, sudoku_hard_3.

## Reading the figures

[Ablation panels](e1_ablation.png) show every instance separately. [N-Queens scaling](e1_nqueens.png) uses gaps for incomplete runs. Both axes use backtracks + 1 to include zero. The bar labels show raw counts.

The sequence estimates conditional increments. Do not treat a decrease in backtracks as a guarantee of lower total work, and do not generalize a single instance to every problem in its family. No timing confidence intervals or random-run IQR are claimed.
## Concrete observations

For 8-Queens, C0 records 105 backtracks and C5 records 1. However, C0 uses 876
consistency calls versus 4,434 for C4, illustrating the cost of propagation.
For 16-Queens, adding LCV to MAC increases backtracks from 1 to 47. MRV and
MRV-plus-degree tie on every measured N-Queens size because the unassigned
constraint graph is complete. These are observations about the fixed instances,
not universal rankings of the heuristics.
