# E6: what the model is doing when it orders values

## What E5 left unexplained

E5 measured that the model's ordering solved nqueens6, nqueens8 and nqueens10
with no backtracks. That is a single trajectory per instance, and it says
nothing about why. Every logged decision was therefore rescored offline against
the exact number of solutions behind each candidate value:

| measure over the 18 logged decisions | value |
| --- | --- |
| first choice can still reach a solution | 18 of 18 |
| first choice has the most solutions behind it | 17 of 18 |
| LCV's first choice can still reach a solution, same states | 13 of 18 |
| probability that random ordering gets all 18 | 0.0002 |
| mean agreement of the whole ranking with the true counts | 0.80 |

The result is not luck, and it is more than a good first guess: the ranking
follows the solution counts. At the root of nqueens10 the model's order
corresponds to counts 93, 93, 92, 92, 65, 65, 64, 64, 48, 48, which includes
ranking the edge row above its neighbour. Agreement is perfect at every decision
for n = 6 and n = 8, and for n = 10 it is perfect at the root, poor in the
middle of the search and good again near the leaves.

## Two explanations, and what would tell them apart

Recall. Solutions of the ordinary N-Queens problem are published in bulk, and
the model may simply know how they are distributed. Computation. The model may
work out, while answering, which values lead to solutions.

Asking the model which it does is not evidence: an explanation produced on
request is another output, not a record of the process. The two explanations
are separated by interventions on which they disagree.

| intervention | recall predicts | computation predicts |
| --- | --- | --- |
| boards with a fifth of the squares removed, generated here | agreement falls to chance | agreement holds |
| lower or higher reasoning effort | no change | agreement rises with effort |
| reasoning tokens against solutions behind the decision | flat | grows with the subproblem |

A blocked board keeps the name, the rules and the prompt wording and removes
only the possibility that its solutions were ever tabulated. It also has fewer
candidates per decision, so computing on it is if anything easier: a collapse
there is hard to attribute to difficulty.

## Design

The unit is one ordering decision, not one solve. For each decision the exact
solution count behind every candidate is computed by a bitmask search written
separately from the project solver and validated against OEIS A000170 and
against that solver (`--self-check`). Decisions are drawn through live prefixes
in the static variable order E5 used, and kept only when their candidates differ
in solution count. Because decisions are independent they run in parallel, and
because the truth is exact each one has a chance baseline.

Boards: the ordinary board for n = 6, 8, 10, 12, and three seeded blocked boards
for each of n = 8, 10, 12. Depths 0 to 4, reported as root, mid (1-2) and deep.
Every decision is asked at medium effort; the n = 10 decisions are also asked at
low and high.

Measures: whether the first choice has the most solutions behind it, whether it
can reach a solution at all (on decisions where some value cannot), and the
agreement of the full ranking with the true counts, from -1 to 1 with chance at
zero. LCV and static ordering are scored on the same decisions.

## Expectation recorded before execution

The depth profile already seen at n = 10 suggests neither pure explanation but a
mixture: recall where tables exist, which is the root of ordinary boards, and a
short lookahead where the remaining subproblem is small, which is near the
leaves. If so, agreement at the root should be high on ordinary boards and near
chance on blocked boards; agreement deep in the search should be high on both;
and effort should help in the middle and at depth but not at the ordinary root.
A result that contradicts this is as reportable as one that fits.

No prediction is made for the root of the ordinary n = 12 board, where it is
unknown whether the distribution is familiar to the model.

## The clique claim in E4 was confounded

E4 reported that unsatisfiable graphs containing a K4 cost a median of zero
reasoning tokens and K4-free ones about 45. Those two groups also differ in
order (10 against 11 vertices) and in edge count (17 against 20 or 21), so the
comparison does not isolate the clique.

The `k4pair` family holds the graph fixed. Each of the five K4-free
unsatisfiable graphs appears three times: unchanged, with one added edge that
completes a K4, and with one added edge that completes none and closes as many
new triangles where such an edge exists. All three are unsatisfiable, since
adding an edge cannot make a graph colourable.

Expectation: the K4 variant falls to about zero reasoning tokens and the control
stays near the unchanged graph. If the control also falls, the earlier
difference was about size or density and not about the clique.

```sh
python -m csp.experiments.e4_llm_direct --family k4pair --output results/k4pair ...
python -m csp.experiments.e6_ordering_probe --output results ...
```

## Second round: larger boards

The first round stopped at depth 4 and at n = 12. Summarised by solutions
behind the decision it looked as if few solutions made the model right. Cut by
queens still to place, the same decisions fit a different account at least as
well, and the two cannot be told apart on boards that small. `--big` draws 100
risky decisions on the ordinary n = 14 and n = 16 boards at every depth,
oversampling the kind on which the accounts disagree. The re-analysis, both
accounts and the expectations recorded before the run are in
`docs/E7_SCALING.md`.

```sh
python -m csp.experiments.e6_ordering_probe --big --output results/e6_big ...
```

## Limitations

The model is observed from outside. Reasoning tokens are a count, not a
transcript, so they show that effort was spent and not on what. The
interventions discriminate between behavioural explanations; they cannot show
that either is how the model works internally. Blocked boards alter the solution
landscape as well as familiarity, which the chance baselines and the same-state
LCV scores partly control. Sample sizes are tens of decisions per cell, enough
to separate agreement near one from agreement near zero and not finer effects.
