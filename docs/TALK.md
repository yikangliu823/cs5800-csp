# Three-minute presentation draft

## 0:00 to 0:30 - Question and method

My question is how much each additional heuristic changes the cost of CSP
backtracking. I implemented the shared Python core and compared six configurations
across fourteen fixed instances: six N-Queens sizes, six Sudoku puzzles, Australia,
and the contiguous United States. That gives 84 first-solution trials. Every trial
uses the same counting rules and a ten-second solver limit.

Show the configuration key above the ablation figure. Explain that C4 replaces
forward checking with MAC; this is an incremental comparison, not a full factorial
experiment.

## 0:30 to 1:25 - A concrete improvement and its cost

Focus on the 8-Queens panel. The static solver records 105 backtracks. MRV reduces
that to 67, forward checking reaches 44, MAC reaches 2, and adding LCV reaches 1.
But fewer backtracks do not automatically mean less work: the static configuration
makes 876 consistency calls, while MAC makes 4,434. We therefore report all four
counters, rather than declaring a winner from one number.

The degree heuristic ties with MRV on N-Queens because every unassigned variable
has the same number of unassigned neighbors in the complete constraint graph.
That tie is expected, not evidence that the implementation failed.

## 1:25 to 2:15 - Where the improvement stops

Show the N-Queens scaling plot. The static 30-Queens run times out, so its endpoint
is absent rather than plotted as an exact cost. In the whole matrix, 77 trials
solve and seven time out; all seven timeouts belong to the static baseline.

Now point to 16-Queens. MAC alone records one backtrack, while adding LCV records
47. LCV changes which branch is explored first, so it can make this particular
search worse. The trend is also not monotonic in board size, because we stop at
the first solution rather than enumerate the entire search tree.

## 2:15 to 3:00 - Verification and conclusion

Before interpreting these measurements, I checked all six configurations against
92 solutions for 8-Queens, 18 for Australia, and zero for the triangle and K4
counterexamples. The six Sudoku fixtures each have one solution under enumeration.
An additional independent table-based corpus matched 600 solver counts against
exhaustive enumeration. C's independent checker and external comparison remain
part of the group integration stage.

The result is conditional: propagation can sharply reduce search failures, but
heuristic overhead and search ordering still matter. The full raw data, timeout
states, solution records and source revision are available in the repository.

## Display notes

Use the N-Queens plot at full slide width. For the ablation figure, zoom to the
8-Queens and 16-Queens panels while speaking; retain the full 14-panel figure as
backup. Explain that the axis is backtracks plus one on a log scale; bar labels
are the original counts. Do not present timed-out partial counters as final costs.
