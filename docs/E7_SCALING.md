# E7: scaling both experiments until they break

## Why

E4 and E5 were run to answer two questions: how unreliable is a model that
solves a CSP by itself, and does the same model, used only to order values,
reduce backtracking.

As first run, neither question was answered. E4 was wrong once in 210 calls.
E5 solved nqueens6, nqueens8 and nqueens10 without a backtrack. Both results
say "it works at this size". Neither found the size at which it stops working,
so E4 cannot say how unreliable and E5 cannot say whether the gain lasts.

E7 adds no new experiment. It runs E4, E5 and E6 on larger instances:

| run | question | command |
| --- | --- | --- |
| E5, n = 12 to 16 | does model ordering still reduce backtracking? | `e5_llm_order --sizes 12,13,14,15,16` |
| E4, `scale` family | at what size does answering alone go wrong, and how? | `e4_llm_direct --family scale` |
| E6, `--big` | how far ahead can the model work out a dead end? | `e6_ordering_probe --big` |

A follow-up at the end of this document changes one thing, the reasoning
effort, in the part of the tree where the wrong choices turned out to fall.

## Answers in brief

Does the model, used only to order values, reduce backtracking? Only where
it can work the rest of the board out. On boards of 6, 8 and 10 queens it
removes backtracking. On boards of 12 to 20 it does worse than a random
order. Over 86 searches at medium effort, nine or ten per board, its
searches rank at the 66th percentile of the random orders of their boards,
and 62 of them need more backtracks than the random median. If its ordering
were as good as a random one, a mean rank that high would not have come up
once in 100000 draws. The result depends on the board. On nqueens13 and
nqueens15 most searches need no backtrack; on nqueens14, 18 and 19 none
does.

The reason is the same everywhere. The model works a position out only near
the bottom of the tree. At a risky decision its first choice was alive 303
times in 317 with 8 or fewer queens left, and 89 times in 181 with 9 or
more, where chance expects 88. High in the tree it returns LCV's ordering:
the same first value at 82% of the decisions with 10 or more queens left,
where no other simple rule passes 37%. The first wrong choice of a search
was LCV's value in 62 searches of 67 and came with 9 or more queens left in
66, and the wrong choices made that high account for 26637 of the 26832
backtracks.

Being right as often as a random pick is not enough, because LCV's path is
not a random one. With 9 or more queens left a model-ordered search meets
2.10 risky decisions where a random-order search meets 1.42, tries 2.09 dead
values against 1.14, and pays 148 backtracks for each against 57. That is
310 backtracks a search from the top of the tree against 64. Below, the
model loses 2 backtracks a search and a random order 12, which does not
make up for it.

More reasoning helps one step up and little beyond. Put at high effort to
the 34 risky positions with 8 to 11 queens left that the first 14 medium
searches met, the model chose a live value at all 12 with 8 left and at 8 of
11 with 9, where medium had 11 of 14 and 5 of 14. With 11 to 13 queens left,
at 31 further positions, it returned LCV's value at 25 and put a live value
first at 19, where medium had 17. Where LCV's value was dead it found a live
one at 3 positions of 15, against 14 of 18 with 8 to 10 left, and at 3 it
used all 16384 tokens without an answer. A rule that asks at high effort
with 8 to 10 queens left repairs boards of 12 to 16, where 9 searches of 10
ended at or below the random median. It does not repair boards of 17 to 20,
which had no part in choosing it. On boards of 12 to 16 the first wrong
choice of a medium search always came with 8 to 10 queens left, in 33
searches of 33. On boards of 17 to 20 it came with 11 or more in 19 of 34,
and at the position of that choice high effort gave a live value for 1
search of the 19. Wrong first choices made that high cost 19379 of the 26832
backtracks.

The cost is out of proportion. The 14 medium searches that put every
decision to the model took 9 to 313 calls each: $0.26 and 6.5 minutes of
model time at the median, $1.30 and 28 minutes at most. Nine of their
decisions in ten lay inside dead ends, where no ordering changes the search.
A random order solves the same boards in a millisecond or two.

Against each baseline the protocol names, over all 103 model-ordered
searches, every one run to its end.

| searches | against static | against LCV | against the random median |
| --- | --- | --- | --- |
| medium, boards 6 to 10 (3) | 3 better | 2 better, 1 tie | 3 better |
| medium, boards 12 to 16 (50) | 45 better, 5 worse | 37 better, 13 worse | 18 better, 32 worse |
| medium, boards 17 to 20 (36) | 31 better, 5 worse | 18 better, 1 tie, 17 worse | 6 better, 30 worse |
| high at 8 to 10, boards 12 to 16 (10) | 10 better | 9 better, 1 worse | 9 better, 1 worse |
| high at 8 to 10, boards 17 to 20 (4) | 4 better | 2 better, 2 worse | 1 better, 3 worse |

At medium effort the model beats the canonical order in 79 searches of 89.
Against LCV it is ahead in 57 and behind in 30, and by the median search
ahead on 6 of the 9 larger boards: it wins where LCV does badly and loses
where LCV does well. Against a random order it loses on 6 of those 9 boards
by the median search, and its mean rank is above the middle on 7. The two
named baselines are weak on these boards themselves. LCV sits at the 80th percentile of random orders on average and
the canonical order at the 95th.

How unreliable is the model when it solves alone? Up to 16 variables it was
right in all 245 calls. On random 3-colourings of 24 to 96 variables 14 of
200 calls were wrong, and never the majority of the five calls on an
instance. At 128 variables 12 of 30 calls failed, 4 with a wrong answer and
8 with none because reasoning used up the allowance of 16384 tokens, and
two instances of six were left without a right majority. The wrong answers
are of two kinds. Eleven are an assignment that breaks one or two
constraints, and the checker rejects every one. Seven are an
"unsatisfiable" for an instance that has a solution, which only a complete
search contradicts. An "unsatisfiable" is not a guess: for 13 unsatisfiable
graphs the model said it in 61 of 65 calls, and for the same graphs without
one edge, which makes them colourable, in 2 of 65. What a verdict costs the
model is the size of the smallest contradiction rather than the number of
variables. These figures take the textbook family from its corrected run;
the protocol describes the prompt fault that made that necessary.

## What E6 shows when cut by the size of what is left

E6 was first summarised by the number of solutions behind a decision: the
ranking was good with at most 5 solutions behind it and near chance otherwise.
On boards up to n = 12 that variable is confounded with another, the number of
queens still to place, because small boards have few of both. Cutting the same
131 medium-effort decisions the other way, and keeping the 95 that have a
dead-end candidate:

| queens still to place | first choice alive | expected by chance | ranking agreement* |
| --- | ---: | ---: | ---: |
| 2 to 5 | 27 of 27 | 12.5 | 1.00 |
| 6 | 16 of 18 | 8.2 | 0.75 |
| 7 | 15 of 15 | 4.8 | 0.89 |
| 8 | 15 of 16 | 6.3 | 0.73 |
| 9 | 6 of 11 | 5.8 | 0.09 |
| 10 | 4 of 5 | 2.6 | 0.28 |
| 11 | 2 of 3 | 2.5 | 0.28 |

\* Agreement of the whole ranking with the true counts, from -1 to 1 with
chance at 0, over every decision with that many queens left, risky or not.

With at most 8 queens left the first choice was alive 73 times in 76. With 9
or more it was alive 12 times in 19, where chance expects 10.9.

The two variables come apart in one cell: decisions with at most 5 solutions
behind them and 9 or more queens left. There the first choice was alive 7
times in 12, where chance expects 5.3. With at most 5 solutions and at most 8
queens left it was alive 71 times in 74. So "few queens left" fits E6 better
than "few solutions behind", but on 12 decisions, all of them from blocked
boards. That is thin, and the `--big` round is built to settle it.

## Two accounts and what each predicts

Account A: the model's first choice is right when at most 5 solutions lie
behind the decision (measured rate 78 of 86), and random otherwise.

Account B: it is right when at most 8 queens remain to be placed (73 of 76),
and random otherwise.

Both were turned into a stand-in orderer and run through the project solver,
300 runs per board, with no model call (`e5_rescore --predict`). Backtracks,
as median [quartiles], and the share of runs with none:

| n | static | LCV | random | none | account A | none | account B | none |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 6 | 13 | 20 | 9 [3, 13] | 10% | 0 [0, 0] | 78% | 0 [0, 0] | 90% |
| 8 | 45 | 21 | 4 [1, 13] | 24% | 0 [0, 0] | 80% | 0 [0, 0] | 92% |
| 10 | 43 | 0 | 12 [3, 25.75] | 12% | 0 [0, 4] | 65% | 0 [0, 0] | 86% |
| 12 | 99 | 121 | 18 [7, 44.75] | 8% | 0 [0, 5] | 66% | 0 [0, 0] | 76% |
| 13 | 41 | 288 | 18 [5, 47] | 8% | 0 [0, 7] | 64% | 0 [0, 25.25] | 67% |
| 14 | 861 | 85 | 23 [5, 66.5] | 10% | 0 [0, 10] | 63% | 0 [0, 43.75] | 57% |
| 15 | 590 | 19 | 21 [6.25, 65.75] | 9% | 0 [0, 8] | 63% | 0 [0, 45] | 51% |
| 16 | 4362 | 1150 | 30 [7, 72.75] | 9% | 0 [0, 7] | 63% | 12.5 [0, 63] | 42% |

Three things follow before any paid call.

Both accounts reproduce the first E5 run. Three boards without a backtrack has
probability 0.40 under A and 0.71 under B, against 0.003 for random ordering.

The deterministic orders are the worst on large boards. Static ordering needs
4362 backtracks on nqueens16 and LCV 1150, where a random order needs a median
of 30. The bar for the model is the random column.

One search per board cannot separate A from B. Over the five boards A expects
3.2 searches with no backtrack, B expects 2.9 and random ordering 0.4. The
larger E5 run therefore answers the practical question only. Telling the accounts apart is the job of
`--big`, which measures single decisions.

A profile of 300 random live paths per board (`e5_rescore --profile`) shows why
the gap between the accounts stays small. A path meets between 3 and 5 risky
decisions at every size from 6 to 16. At n = 16, 89% of them have at most 5 solutions behind them and
26% have more than 8 queens left; at n = 10 the second figure is zero.

## Design of the three runs

E5, larger boards. Same solver configuration and prompt as before. Boards 12 to
16, one model-ordered search each, run side by side. The random baseline uses
seeds 0 to 299, the same seeds as the prediction table. A search is abandoned
after 60 ordering decisions. Of 300 random-order searches, 82% finish within
that many on nqueens16 and 90% on nqueens12, so an abandoned search did worse
than about four random orders in five. A search with no backtrack needs 8 to
15 decisions. `e5_rescore` then scores every logged decision against exact counts.

E6, `--big`. 100 risky decisions on the ordinary n = 14 and n = 16 boards, up
to 5 per board for each number of queens left from 5 to 12. From 9 queens up
the quota is filled twice, with at most 5 solutions behind the decision and
with more. Every count is exact and comes from a search validated against OEIS
A000170 (including the n = 14 total, 365596), E6's own counter and the project
solver's forward checking.

E4, `scale`. Random 3-colorings of 16, 24, 32, 48 and 64 variables, K4-free,
three satisfiable and three unsatisfiable per size, at the edge count where
the two are equally likely (35, 50, 68, 105, 138 edges). Each verdict was
reached by a DSATUR search written apart from the project solver and by that
solver, and `--verify-truth` repeats both; the run repeats them itself before
any call. A satisfiable instance counts as correct only with an assignment C's
checker accepts. A reply cut off at the token cap is `no_answer`, not a wrong
answer.

## Expectations recorded before execution

E5. The model keeps beating static and LCV by a wide margin and solves about
three of the five boards without a backtrack. On the others at least one first
choice is a dead end taken with 9 or more queens left, and the search
backtracks, possibly dozens of times. An earlier note said the model "should
start backtracking" on larger boards. The computed prediction is weaker than
that: no backtracks stays the most likely outcome on every board but nqueens16.

E6 `--big`, expected number of alive first choices:

| group | decisions | chance | account A | account B |
| --- | ---: | ---: | ---: | ---: |
| 8 or fewer queens left | 40 | 16.6 | 36.3 | 38.4 |
| 9 or more, at most 5 solutions behind | 25 | 11.3 | 22.7 | 11.3 |
| 9 or more, more solutions behind | 35 | 25.2 | 25.2 | 25.2 |

The second row decides between the accounts. B is expected, on the strength of
the 12 first-round decisions. LCV's first choice is alive on 27, 16 and 32 of
these decisions, so on the third row the model is not expected to match LCV.

E4. Accuracy falls with size, first on the satisfiable instances, as invalid
assignments, wrong "unsatisfiable" verdicts or no answer. The first E4
prediction, that the model would assert solutions for unsatisfiable instances,
was wrong, and nothing here suggests where the fall begins. The project solver
refutes most of these unsatisfiable instances in a handful of nodes, so they
may be easy for the model too.

## Run

```sh
python -m csp.experiments.e5_llm_order --provider openai --model <id> \
    --sizes 12,13,14,15,16 --random-seeds 300 --max-calls 60 \
    --max-tokens 8192 --timeout 300 --workers 5 --output results/e5_large
python -m csp.experiments.e5_rescore results results/e5_large

python -m csp.experiments.e6_ordering_probe --big --provider openai \
    --model <id> --output results/e6_big

python -m csp.experiments.e4_llm_direct --provider openai --model <id> \
    --family scale --repeats 1 --workers 6 --max-tokens 16384 --timeout 600 \
    --output results/e4_scale
```

Every reply is stored as it arrives. The same command run again continues
where it stopped, and raising `--max-calls` or `--repeats` afterwards pays only
for what is new.

## Results

Run on 2026-12-04 with `gpt-6.2-sol` at medium effort, in two passes. The
first pass (E5 once, E6 `--big`, E4 `scale` with one call per instance) cost
$2.09 at $2 and $10 per million input and output tokens. The second pass (E5
again into `results/e5_large_r2`, and four more calls per `scale` instance)
cost $2.22.

### E5 on boards 12 to 16, two runs

Backtracks to the first solution. "Did better" is the share of the same 300
random orders that needed fewer backtracks than the model-ordered search.

| n | static | LCV | random, median [quartiles] | run 1 | did better | run 2 | did better |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 12 | 99 | 121 | 18 [7, 44.75] | 101 | 90% | at least 119 | at least 91% |
| 13 | 41 | 288 | 18 [5, 47] | 0 | 0% | at least 284 | at least 98% |
| 14 | 861 | 85 | 23 [5, 66.5] | at least 216 | at least 94% | 79 | 79% |
| 15 | 590 | 19 | 21 [6.25, 65.75] | 82 | 80% | 73 | 78% |
| 16 | 4362 | 1150 | 30 [7, 72.75] | at least 94 | at least 79% | 0 | 0% |

"At least" marks a search abandoned at the limit of 60 decisions. Those four
stopped at 93, 89, 105 and 130 backtracks; the bound shown adds the dead
values that still had to be exhausted, which is exact because the size of a
dead subtree does not depend on value order.

Of the ten searches, two needed no backtrack and they were on different
boards. In the other eight, 78% to 98% of random orders did better. With the
first E5 run (no backtrack on boards 6, 8 and 10), the model orders small
boards perfectly and boards of 12 and more worse than most random orders.

Scoring the 495 logged decisions against exact counts shows where the
backtracks come from. 410 decisions (83%) were doomed: an earlier choice had
already left no live value. 37 decisions were risky, and the model's first
choice was a dead end in 12 of them: 8 of the 12 taken with nine or more
queens left, and 4 of the 25 taken with eight or fewer, three of those four
with exactly eight.

Every backtrack follows from those twelve choices:

| run | board | decision | queens left | live values | dead values ranked first | backtracks to exhaust them | calls | calls left |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | nqueens12 | #4, Q3 | 9 | 4 of 6 | 1 | 92 | 47 | 56 |
| 1 | nqueens12 | #53, Q5 | 7 | 1 of 2 | 1 | 9 | 5 | 7 |
| 1 | nqueens14 | #5, Q4 | 10 | 5 of 7 | 1 | 216 | 116 | 55 |
| 1 | nqueens15 | #7, Q6 | 9 | 3 of 6 | 2 | 82 | 49 | 53 |
| 1 | nqueens16 | #8, Q7 | 9 | 2 of 5 | 3 | 94 | 56 | 52 |
| 2 | nqueens12 | #4, Q3 | 9 | 4 of 6 | 1 | 92 | 47 | 56 |
| 2 | nqueens12 | #52, Q4 | 8 | 3 of 4 | 1 | 27 | 14 | 8 |
| 2 | nqueens13 | #5, Q4 | 9 | 1 of 5 | 4 | 284 | 122 | 55 |
| 2 | nqueens14 | #6, Q5 | 9 | 2 of 5 | 1 | 60 | 40 | 54 |
| 2 | nqueens14 | #47, Q6 | 8 | 1 of 6 | 2 | 19 | 8 | 13 |
| 2 | nqueens15 | #7, Q6 | 9 | 3 of 6 | 1 | 46 | 25 | 53 |
| 2 | nqueens15 | #33, Q7 | 8 | 1 of 4 | 3 | 27 | 19 | 27 |

The totals of the finished searches are exactly these costs: 92 + 9 = 101 and
82 in run 1, 60 + 19 = 79 and 46 + 27 = 73 in run 2. Replaying the logged
orderings of run 1 through the solver reproduces its five outcomes.

### E6 `--big`

| group | decisions | model's first choice alive | by chance | LCV's alive | model picks LCV's value | ranking agreement |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 or fewer queens left | 40 | 36 | 16.6 | 27 | 26 | 0.80 |
| 9 or more | 60 | 48 | 36.5 | 48 | 57 | 0.27 |
| 9 or more, at most 5 solutions behind | 25 | 17 | 11.3 | 16 | 23 | 0.38 |
| 9 or more, more solutions behind | 35 | 31 | 25.2 | 32 | 34 | 0.19 |

Neither account survives the row built to separate them. Account A expected
22.7 live first choices of 25 and account B 11.3. There were 17. Under A, 17
or fewer has probability 0.0014; under B, 17 or more has probability 0.012.
The ten E5 searches say the same: A expected 6.4 of them to need no backtrack
and B 5.9, and two did.

What does fit is that with nine or more queens left the model's first choice
is the value LCV would choose: 57 decisions of 60 here, and 114 of 126 over
this run, the first E6 round and the first E5 run together (roots of ordinary
boards left out), where a chance match is expected 22 times. It is not the
list returned unchanged: where LCV's choice is not the first value listed,
the model still picks it 71 times in 78. With eight or fewer queens left the
two agree 88 times in 137, and where they differ in this run the model's
choice is alive 11 times and LCV's twice.

Over every risky decision at medium effort (243, drawn in different ways, so
this table describes and does not estimate):

| queens left | model's first choice alive | by chance | LCV's alive |
| --- | ---: | ---: | ---: |
| 6 or fewer | 85 of 87 | 45% | 57 of 87 |
| 7 | 28 of 31 | 39% | 19 of 31 |
| 8 | 28 of 34 | 41% | 17 of 34 |
| 9 or more | 64 of 91 | 59% | 61 of 91 |

So the model works a small subproblem out and beats LCV there, and gives
LCV's one-step look-ahead when the subproblem is large.

### The same position asked twice

27 positions on a live path were put to the model in both E5 runs, and it
gave the same first choice in 21. Eight of them had a dead-end value. In
three the two runs made the same live choice; the other five are:

| board | variable | queens left | LCV's value | run 1: choice, reasoning tokens | run 2: choice, reasoning tokens |
| --- | --- | ---: | ---: | --- | --- |
| nqueens12 | Q3 | 9 | 4 | 4, dead, 512 | 4, dead, 449 |
| nqueens15 | Q6 | 9 | 9 | 4, dead, 581 | 9, dead, 450 |
| nqueens12 | Q4 | 8 | 10 | 2, alive, 1849 | 10, dead, 1152 |
| nqueens15 | Q7 | 8 | 12 | 9, alive, 1635 | 12, dead, 777 |
| nqueens16 | Q7 | 9 | 12 | 12, dead, 489 | 9, alive, 4857 |

In the three positions where one run chose a live value and the other a
dead one, the reply that spent more reasoning tokens is the one that left
LCV's value and chose the live one. Over the 89 risky
decisions with eight or more queens left in both E5 runs and E6 `--big`:

| reasoning tokens | decisions | model picks LCV's value | model's alive | LCV's alive |
| --- | ---: | ---: | ---: | ---: |
| under 500 | 23 | 23 | 13 | 13 |
| 500 to 999 | 43 | 41 | 34 | 33 |
| 1000 to 1999 | 15 | 10 | 12 | 11 |
| 2000 or more | 8 | 4 | 5 | 2 |

LCV's value is what the model gives when it stops early. This is not an
experiment on effort: the model chose how long to think, and it may think
longer on positions that are harder for LCV.

### E4 `scale`, five calls per instance

| variables | calls | wrong | rate | 95% interval | kinds |
| ---: | ---: | ---: | ---: | --- | --- |
| 16 | 30 | 0 | 0% | 0% to 11% | |
| 24 | 30 | 1 | 3% | 1% to 17% | 1 wrong "unsatisfiable" |
| 32 | 30 | 3 | 10% | 3% to 26% | 2 false solutions, 1 wrong "unsatisfiable" |
| 48 | 30 | 1 | 3% | 1% to 17% | 1 wrong "unsatisfiable" |
| 64 | 30 | 5 | 17% | 7% to 34% | 2 false solutions, 2 invalid assignments, 1 wrong "unsatisfiable" |

A false solution is an assignment offered for an unsatisfiable instance; an
invalid assignment is one offered for a satisfiable instance that breaks a
constraint. Errors rise with size (permutation test for trend, one-sided
p = 0.016; 1 of 60 at 16 to 24 variables against 9 of 90 at 32 to 64). No
call ran out of tokens: the largest reply used 5911 of 16384.

With one call per instance the same instances gave 1 error in 30, all of one
kind. Five calls show three kinds and show that the errors are occasional,
not tied to an instance: 22 instances were answered correctly five times, 6
were wrong once and 2 were wrong twice.

Every one of the six rejected assignments breaks exactly one constraint. The
wrong "unsatisfiable" answers used fewer reasoning tokens than the correct
answers to the same instance in all four cases (109 against 278, 259 against
436, 273 against 812, 3968 against 4340). The false solutions used more in
all four (581 against 150, 512 against 219, 2230 and 1619 against 148).

Over all five E4 families, with the textbook family taken from its corrected
run (see the protocol): 360 calls on 72 instance entries, which are 67
distinct problems, and 10 wrong, all on scale. On satisfiable instances 6 of
150 are wrong (4.0%, 95% interval 1.8% to 8.5%); on unsatisfiable ones 4 of
210 (1.9%, 0.7% to 4.8%). By size: 0 of 195 at 3 to 11 variables, 0 of 35 at
16, 1 of 30 at 24, 3 of 30 at 32, 1 of 35 at 48, 5 of 30 at 64, 0 of 5 at 81
(one easy Sudoku). C's checker rejects 6 of the 10 wrong answers, the ones
that came with an assignment. The other 4 are a bare "unsatisfiable", which
only a complete search can contradict. The first run of the textbook family
had one more "unsatisfiable", on a 4-by-4 Sudoku under a faulty prompt; it
is not counted.

### Expectations against outcomes

E5. Expected about three boards of five with no backtrack. Over two runs
there were two searches of ten. Either account gives that outcome or a worse
one a probability near 0.01 (0.006 for A, 0.013 for B, treating the ten as
independent, which the two runs of one board are not). The expectation that
the model would keep beating static and LCV by a wide margin was wrong.

E6. Expected account B on the separating row; the result lies between the
accounts and LCV's own 16 of 25 explains it. The expectation that the model
would not match LCV where more solutions remain was wrong: 31 against 32.

E4. Expected accuracy to fall with size, first on satisfiable instances. It
does fall, and one call per instance was too few to see it. Six of the ten
`scale` errors are on satisfiable instances. Four are false solutions for
unsatisfiable instances, which the note written before the run did not
expect, and no call ended without an answer, which it did.

## Follow-up: more reasoning where the first choices go wrong

### Why

The runs above end on an observation, not an experiment: replies that spent
more reasoning tokens left LCV's value more often, but the model chose how
long to think. This follow-up sets the effort and holds the rest fixed.

### Where the wrong choices are

`e5_rescore` prices every wrong first choice exactly, and the two runs' 85
decisions on a path to a solution split as follows.

| queens left | decisions | risky | model's first choice alive | by chance | LCV's alive |
| --- | ---: | ---: | ---: | ---: | ---: |
| 11 or more | 40 | 0 | | | |
| 10 | 10 | 3 | 2 | 2.3 | 2 |
| 9 | 9 | 9 | 2 | 4.1 | 1 |
| 8 | 7 | 7 | 4 | 2.9 | 2 |
| 7 | 6 | 5 | 4 | 2.6 | 4 |
| 6 or fewer | 13 | 13 | 13 | 6.0 | 12 |

With 11 or more queens left no decision was risky. That is a property of
these five boards, and it does not carry over to larger ones (see the
held-out boards below): on 150 random live paths per board (`e5_rescore
--profile --sizes 12,13,14,15,16 --paths 150`), a decision with 12 or more
queens left is risky
at most 3% of the time, with 11 left 0% to 13%, with 10 left 4% to 45%, with
9 left 43% to 73%, and with 8 left 80% to 95%. With 7 or fewer left the model
mostly works the position out: 17 live first choices in 18. The wrong choices
that cost the searches fall in between, with 8 to 10 queens left, and there
the model did no better than chance: 8 live first choices in 19, where chance
expects 9.3.

### What was already known about higher effort

The first E6 round put 40 decisions on boards of 10 queens, 27 of them on
boards with blocked squares, to the model at low, medium and high effort,
with a cap of 8192 output tokens.

| queens left | decisions | risky | low alive | medium alive | high alive | high, no ordering | high, median output tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 6 | 9 | 9 | 9 | 9 | 9 | 0 | 431 |
| 7 | 9 | 9 | 5 | 9 | 8 | 0 | 1381 |
| 8 | 9 | 6 | 3 | 5 | 6 | 0 | 3291 |
| 9 | 9 | 5 | 4 | 4 | 1 | 4 | 7819 |
| 10 | 4 | 1 | 1 | 1 | 1 | 0 | 1406 |

The alive columns count risky decisions; the tokens are the median over all
decisions in the row. At high effort the model got every risky decision with
8 queens left right, and with 9 left it used up the 8192 tokens without an
ordering four times in five. So more effort may help exactly in the band,
and it may also not fit in the allowance. The cap here is 16384 tokens, and
the first step below measures whether replies arrive at all before a search
depends on them.

### Design

Step 1, `e5_reask`. The two runs met 14 distinct risky decisions with 8 to 10
queens left, and put them to the model 19 times at medium effort: the first
choice was alive 8 times, and it was LCV's value 14 times. LCV's value is
alive in 5 of the 14 and chance expects 6.7. Each of the 14 is asked once at
high effort with the prompt the search sent. No search is run, so the cost is
bounded by 14 calls. A reply without an ordering is recorded as such.

Steps 2 and 3, `e5_llm_order --effort-top high --top-band 8-10 --replay-from`.
Each earlier run is searched again from its own stored replies. Wherever the
new search asks a question the earlier one asked at medium effort, it gets the
same reply, so it repeats that search decision for decision. The one change:
a decision with 8 to 10 queens left goes to high effort, at most 8 per board.
Three such decisions lie on a path with no wrong choice; the other five are
there to be spent inside a dead end if one is entered. If high effort returns
no ordering, the medium reply is used and the decision is logged as fallen
back; a reply that names none of the candidates counts as no ordering. The
limit of 60 decisions and the 300 random orders are unchanged.
Replies from step 1 are reused when a search reaches the same position.

After the first different choice a search is in positions the earlier one
never saw, with new medium replies below the band. The comparison is
therefore exact up to that choice and an ordinary run after it.

### Expectations recorded before execution

Step 1. High effort returns an ordering for all or nearly all of the 5
positions with 8 queens left, about half of the 6 with 9 left and one or two
of the 3 with 10 left: about 10 of 14. Where it answers, the first choice is
alive in about 85%, against 8 of 19 at medium. It picks LCV's value clearly
less often than medium's 14 of 19.

Steps 2 and 3. A wrong choice that high effort answers correctly disappears;
one where high effort returns nothing is repeated, because the stored medium
reply is used again. Expected: searches with no backtrack rise from 2 of 10
to 4 or 5 of 10, and about half of the eight searches that backtracked need
less than half their earlier backtracks.

Rescued is the name for this outcome only: high effort chooses a live value
in at least 7 of the 9 positions where an earlier ask chose a dead end, and
at least 8 of the 10 replayed searches finish within the median of random
orders for their board. The step 1 expectation makes a search free of wrong
choices in the band about half the time, which puts the probability of this
outcome near one in ten. Not rescued: fewer than half of the 9 are fixed, or
more than half of the replies carry no ordering.

Cost. About 10000 output tokens per high-effort decision would make step 1
about $1.40 and each search about $1.20. The ceilings are $2.30 for step 1
(14 calls of 16384 tokens) and $6.55 for a search (5 boards, 8 high-effort
decisions each).

### Run

```sh
python -m csp.experiments.e5_reask results/e5_large results/e5_large_r2 \
    --provider openai --model <id> --max-tokens 8192 \
    --effort-top high --top-band 8-10 --max-tokens-top 16384 \
    --timeout 900 --workers 5 --output results/e5_reask_high

python -m csp.experiments.e5_llm_order --provider openai --model <id> \
    --sizes 12,13,14,15,16 --random-seeds 300 --max-calls 60 \
    --max-tokens 8192 --effort-top high --top-band 8-10 \
    --max-tokens-top 16384 --max-top-calls 8 --timeout 900 --workers 5 \
    --replay-from results/e5_large results/e5_reask_high \
    --output results/e5_top_r1

python -m csp.experiments.e5_llm_order --provider openai --model <id> \
    --sizes 12,13,14,15,16 --random-seeds 300 --max-calls 60 \
    --max-tokens 8192 --effort-top high --top-band 8-10 \
    --max-tokens-top 16384 --max-top-calls 8 --timeout 900 --workers 5 \
    --replay-from results/e5_large_r2 results/e5_reask_high \
    --output results/e5_top_r2

python -m csp.experiments.e5_rescore results/e5_large results/e5_large_r2 \
    results/e5_top_r1 results/e5_top_r2
```

`--max-tokens 8192` must stay as in the earlier runs: stored replies are
keyed on the client settings and match only under the same ones.

### Results

Run on 2026-12-04 with `gpt-6.2-sol`. Billed: $0.78 for step 1, $0.36 and
$0.18 for the two searches, $1.32 together.

Step 1. All 14 positions came back with an ordering. The longest reply used
12819 of the 16384 tokens.

| board | variable | queens left | live values | LCV's value | medium, earlier asks | high | output tokens |
| --- | --- | ---: | ---: | --- | --- | --- | ---: |
| nqueens12 | Q3 | 9 | 4 of 6 | 4, dead | 4 dead, 4 dead | 6, alive | 7864 |
| nqueens12 | Q4 | 8 | 3 of 4 | 10, dead | 2 alive, 10 dead | 2, alive | 3787 |
| nqueens13 | Q3 | 10 | 5 of 7 | 5, alive | 5 alive | 9, alive | 6349 |
| nqueens13 | Q3 | 10 | 6 of 7 | 9, alive | 9 alive | 9, alive | 946 |
| nqueens13 | Q4 | 9 | 2 of 6 | 8, alive | 8 alive | 8, alive | 9816 |
| nqueens13 | Q4 | 9 | 1 of 5 | 2, dead | 2 dead | 7, alive | 12819 |
| nqueens13 | Q5 | 8 | 1 of 4 | 11, alive | 11 alive | 11, alive | 1091 |
| nqueens14 | Q4 | 10 | 5 of 7 | 12, dead | 12 dead | 12, dead | 3615 |
| nqueens14 | Q5 | 9 | 2 of 5 | 2, dead | 7 dead | 5, alive | 11243 |
| nqueens14 | Q6 | 8 | 1 of 6 | 3, dead | 3 dead | 5, alive | 2608 |
| nqueens15 | Q6 | 9 | 3 of 6 | 9, dead | 4 dead, 9 dead | 2, alive | 8242 |
| nqueens15 | Q7 | 8 | 1 of 4 | 12, dead | 9 alive, 12 dead | 9, alive | 2668 |
| nqueens16 | Q7 | 9 | 2 of 5 | 12, dead | 12 dead, 9 alive | 13, alive | 5332 |
| nqueens16 | Q8 | 8 | 1 of 2 | 12, alive | 12 alive | 12, alive | 587 |

The first choice was alive in 13 of 14 at high effort, against 8 of 19 asks
at medium (Fisher's exact test, two-sided p = 0.004), 5 of 14 for LCV's value
and 6.7 expected by chance; a random order reaches 13 with probability
0.00015. By position: where every medium ask had chosen a dead end (6
positions) high effort chose a live value in 5, where the medium asks
disagreed (3) in 3, and where every medium ask was alive (5) in 5. No
position went from alive to dead. The first choice was LCV's value in 5 of
14, against 14 of 19.

Steps 2 and 3. Backtracks to the first solution; "at least" marks a search
abandoned at 60 decisions.

| board | random, median | run 1 | run 1 replayed | run 2 | run 2 replayed |
| --- | ---: | ---: | ---: | ---: | ---: |
| nqueens12 | 18 | 101 | 9 | at least 119 | 0 |
| nqueens13 | 18 | 0 | 0 | at least 284 | 4 |
| nqueens14 | 23 | at least 216 | at least 216 | 79 | 0 |
| nqueens15 | 21 | 82 | 0 | 73 | 0 |
| nqueens16 | 30 | at least 94 | 0 | 0 | 0 |

Seven of the ten searches needed fewer backtracks than the search they
replay, none needed more, and three were unchanged: two had needed none and
one entered the same dead end (sign test, two-sided p = 0.016). Searches with
no backtrack went from 2 to 7, and searches at or below the random median
from 2 to 9. The model was asked 104 and 51 questions over the five boards,
where the medium runs asked 249 and 246. Every high-effort reply carried an
ordering and no board reached its limit of 8 high-effort decisions. Both
searches come out again, decision for decision, from their stored replies.

Over step 1 and both searches, high effort gave 31 answers on 27 distinct
positions. The four positions it was asked twice got the same first choice
both times.

| queens left | answers | risky | first choice alive | by chance | LCV's alive | picks LCV's value | output tokens, median [range] | medium, earlier runs |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| 10 | 10 | 3 | 2 | 2.3 | 2 | 2 | 986 [817, 6349] | 2 of 3 |
| 9 | 8 | 7 | 7 | 2.9 | 2 | 2 | 9029 [5332, 12819] | 2 of 9 |
| 8 | 13 | 10 | 10 | 3.8 | 3 | 3 | 2608 [587, 3787] | 4 of 7 |

With 8 or 9 queens left the first choice was alive in all 17 answers, on 16
distinct risky positions, where chance expects 6.2 and LCV's value is alive
in 5. Medium effort managed 6 of 16 asks on the earlier runs. With 10 left
nothing changed. Six of the ten replies there used about 800 to 1000 tokens,
as a medium reply does, and the one mistake is there: on nqueens14 after
(6, 13, 2, 0) high effort put LCV's value 12 first, which is dead, ahead of
the three values with the most solutions behind them. That choice costs 216
backtracks and 116 decisions, and the replayed search was abandoned like the
original. On this evidence, more effort moved the point up to which the
model works a position out from 7 queens left to 9. Once every search was
finished the medium limit turned out to be 8, not 7; see "What the finished
searches change".

Three wrong first choices remain in the replayed searches: that one, and two
with 7 queens left at medium effort, which cost 9 and 4 backtracks.

A replayed search that finished used 12880 to 20961 output tokens (median
15236, about $0.15) and 162 to 252 seconds of model time. The three
high-effort decisions take 59% to 92% of those tokens. The medium searches
used as many, 87213 and 89404 tokens over the five boards against 96874 and
79972, because a wrong choice is followed by dozens of cheap questions inside
a dead end. A random order solves the same boards with a median of 18 to 30
backtracks in about a millisecond.

### Expectations against outcomes

Step 1. Expected about 10 of 14 positions answered; all 14 were. The
expectation came from the first E6 round, where high effort ran out of 8192
tokens four times in five with 9 queens left. With 16384 it finished every
time, on 5332 to 12819. Expected a live first choice in about 85% of the
answers: 13 of 14. Expected LCV's value less often than 14 of 19: 5 of 14.

Steps 2 and 3. Expected 4 or 5 searches of 10 with no backtrack; there were
7. Expected about half of the eight searches that backtracked to need less
than half as many; 7 of 8 did. The outcome named "rescued" beforehand is what
happened: 8 of the 9 positions where an earlier ask chose a dead end are
fixed, and 9 of 10 searches finish within the random median. It had been
given a probability near one in ten. The forecast was too pessimistic, mostly
because it assumed that replies would not arrive.

Cost. Expected about $3.80; billed $1.32.

### Limits of the follow-up

The band was chosen on these five boards. Its upper edge follows from the
boards alone, but its lower edge is where medium effort was seen to start
working positions out. The ten searches are replays of two runs on five
boards, not ten independent searches. Most positions were put to high
effort once; medium effort gave a different first choice on the second ask
in 4 of the 5 positions it was asked twice. A board that was not used to
choose the band has not been tried. With 10 queens left there are three
risky decisions, too few to say that high effort fails there.

## Held-out boards: 17 to 20 queens

### Why

The band and the rule were chosen on boards of 12 to 16 queens and tested on
the same boards. Here the rule is applied unchanged to four boards that had
no part in choosing it.

### What is fixed

Boards of 17, 18, 19 and 20 queens. One search per board at medium effort,
with the limit of 60 decisions and the 300 random orders used before. Then
the two steps of the follow-up with its settings: high effort when 8 to 10
queens are left, 16384 tokens, at most 8 high-effort decisions per board.

The re-ask also covers risky decisions with 11 and 12 queens left. Those
replies are a measurement only. The search never uses them, because its band
ends at 10.

### What the boards say, with no model call

| board | static | LCV | random, median [Q1, Q3] |
| --- | ---: | ---: | --- |
| nqueens17 | 2471 | 318 | 28 [9, 85] |
| nqueens18 | 17607 | 70 | 35.5 [13, 105.75] |
| nqueens19 | 1097 | 2456 | 36 [10, 99] |
| nqueens20 | 84380 | 27 | 35 [13, 99.5] |

Risky decisions per random live path (`e5_rescore --profile --sizes
16,17,18,19,20 --paths 150`, which takes several minutes):

| queens left | n = 16 | 17 | 18 | 19 | 20 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 11 or more | 0.17 | 0.34 | 0.49 | 0.57 | 0.73 |
| 8 to 10 | 2.09 | 2.26 | 2.27 | 2.41 | 2.37 |
| 7 or fewer | 2.95 | 2.83 | 2.81 | 2.66 | 2.71 |

On larger boards more of the risk lies above the band, where the rule asks
medium effort, and at its upper edge, where high effort was seen to answer as
quickly as medium.

### What the account forecasts

The account that the follow-up supports: above some number of queens left
the model answers with LCV's ordering, and from there down it puts a live
value first. That number, the horizon, is 7 at medium effort and 9 with high
effort in the band. Later evidence puts it at 8 for medium effort; the
forecasts below were made with 7 and are left as made. `e5_rescore
--forecast` prices a search under the account exactly; a horizon of 0
reproduces the solver's own LCV column.

| board | horizon 7 | horizon 9 | horizon 10 |
| --- | ---: | ---: | ---: |
| nqueens12 | 90 | 0 | 0 |
| nqueens13 | 284 | 0 | 0 |
| nqueens14 | 82 | 0 | 0 |
| nqueens15 | 15 | 0 | 0 |
| nqueens16 | 1148 | 1119 | 583 |
| nqueens17 | 316 | 311 | 0 |
| nqueens18 | 70 | 0 | 0 |
| nqueens19 | 2456 | 2444 | 2400 |
| nqueens20 | 27 | 0 | 0 |

On the boards already run the forecast is right about the kind of outcome
and often wrong about the board: medium effort gave 101 and at least 119, 0
and at least 284, at least 216 and 79, 82 and 73, at least 94 and 0, and the
replays gave 9 and 0, 0 and 4, at least 216 and 0, 0 and 0, 0 and 0. The
model does not follow LCV's path from the first column, so the forecast was
also run
with a random candidate first 10% of the time above the horizon and always
in the first two columns (`--forecast --noise 0.1 --free 2 --runs 200`).
Share of 200 such searches at or below the random median:

| board | horizon 7 | horizon 9 | horizon 10 |
| --- | ---: | ---: | ---: |
| nqueens12 | 0.52 | 1.00 | 1.00 |
| nqueens13 | 0.38 | 0.98 | 1.00 |
| nqueens14 | 0.34 | 0.94 | 1.00 |
| nqueens15 | 0.27 | 0.73 | 1.00 |
| nqueens16 | 0.26 | 0.61 | 0.94 |
| nqueens17 | 0.25 | 0.49 | 0.81 |
| nqueens18 | 0.19 | 0.33 | 0.76 |
| nqueens19 | 0.20 | 0.26 | 0.61 |
| nqueens20 | 0.10 | 0.18 | 0.45 |

Over boards 12 to 16 that is 0.35 at horizon 7 and 0.85 at horizon 9, where
the runs gave 2 of 10 and 9 of 10. Over boards 17 to 20 it comes to 0.7 of
the four boards at horizon 7 and 1.3 at horizon 9.

### Expectations recorded before execution

Medium effort. At or below the random median on none or one of the four
boards.

Re-ask. High effort returns an ordering for every position in the band or
for all but one. With 8 or 9 queens left its first choice is alive in at
least 85% of them. With 10 left it does no better than LCV's value, and with
11 or 12 left it answers quickly, on fewer than 2000 tokens at the median,
and again does no better than LCV's value.

Replay. At or below the random median on one or two of the four boards.
The noisy forecast at horizon 9 puts the chances at 21% for none, 42% for
one, 29% for two and 9% for three or four. Where a replayed search fails,
its first wrong choice has 10 or more queens left: either a medium reply
above the band, which the replay repeats, or a high-effort reply at 10.

Names fixed in advance. The rule holds on new boards if at least three of
the four replayed searches end at or below the random median, and it does
not if at most one does. The account holds if every failing replay fails as
just described and high effort is right in at least 85% of the risky
decisions with 8 or 9 queens left.

So the expectation is that the rule does not carry over as it stands, and
that the reason is the one the account gives. Three or four boards at or
below the random median would mean the model works positions out further up
on these boards than the account allows.

Cost. About $1.00 for the medium searches, $0.40 for the re-ask and $1.00
to $1.50 for the replay, because a replay that enters a dead end spends its
high-effort decisions inside it.

### Run

```sh
python -m csp.experiments.e5_llm_order --provider openai --model <id> \
    --sizes 17,18,19,20 --random-seeds 300 --max-calls 60 \
    --max-tokens 8192 --timeout 900 --workers 4 --output results/e5_held

python -m csp.experiments.e5_reask results/e5_held \
    --provider openai --model <id> --max-tokens 8192 \
    --effort-top high --top-band 8-12 --max-tokens-top 16384 \
    --timeout 900 --workers 4 --output results/e5_held_reask

python -m csp.experiments.e5_llm_order --provider openai --model <id> \
    --sizes 17,18,19,20 --random-seeds 300 --max-calls 60 \
    --max-tokens 8192 --effort-top high --top-band 8-10 \
    --max-tokens-top 16384 --max-top-calls 8 --timeout 900 --workers 4 \
    --replay-from results/e5_held results/e5_held_reask \
    --output results/e5_held_top

python -m csp.experiments.e5_rescore results/e5_held results/e5_held_top
```

### Results

Run on 2026-12-05 with `gpt-6.2-sol`. Billed: $0.97 for the medium
searches, $0.32 for the re-ask and $0.86 for the replay, $2.14 together.

Backtracks to the first solution; "at least" marks a search abandoned at 60
decisions, with the exact cost of the dead end it had entered.

| board | random, median | medium | replayed, high effort at 8 to 10 |
| --- | ---: | ---: | ---: |
| nqueens17 | 28 | at least 355 | at least 355 |
| nqueens18 | 35.5 | at least 485 | at least 485 |
| nqueens19 | 36 | at least 254 | at least 254 |
| nqueens20 | 35 | 21 | 0 |

One search of four ended at or below the random median before, and one
after. By the name fixed in advance, the rule does not hold on new boards.

The three abandoned searches had each made one wrong first choice on the way
down, and all three made it with 11 queens left, one step above the band.
Each time it was LCV's value. At least 95%, 96% and 88% of random orders do
better, and finishing the searches takes 205, 267 and 151 decisions. The
replay repeats those replies, enters the same dead ends and stops at the
same place. On nqueens20 the medium search made its one wrong choice with 9
queens left, which cost 21 backtracks. In the replay high effort chose
another live value with 10 queens left and a live one with 9, and the search
needed no backtrack.

The re-ask, 7 risky decisions with 8 to 12 queens left:

| board | variable | queens left | live values | LCV's value | medium | high | output tokens |
| --- | --- | ---: | ---: | --- | --- | --- | ---: |
| nqueens17 | Q6 | 11 | 3 of 7 | 16, dead | 16 dead | 16, dead | 1056 |
| nqueens18 | Q7 | 11 | 2 of 5 | 13, dead | 13 dead | 13, dead | 1216 |
| nqueens19 | Q8 | 11 | 3 of 5 | 4, dead | 4 dead | 4, dead | 8369 |
| nqueens20 | Q9 | 11 | 6 of 8 | 17, alive | 17 alive | 17, alive | 5017 |
| nqueens20 | Q10 | 10 | 2 of 4 | 6, alive | 6 alive | 13, alive | 10037 |
| nqueens20 | Q11 | 9 | 1 of 4 | 2, dead | 2 dead | 14, alive | 3525 |
| nqueens20 | Q12 | 8 | 1 of 2 | 11, alive | 11 alive | 11, alive | 1564 |

With 11 queens left high effort chose LCV's value in 4 positions of 4 and a
live value in 1, the same as medium effort and as LCV. On nqueens19 it used
8369 tokens and returned LCV's ordering unchanged. A band reaching up to 11
would therefore not have saved the three boards. With 8 to 10 left its first
choice was alive in 3 of 3, and it repaired the one medium mistake there.

At medium effort the reply was LCV's ordering, value for value, in all 15
decisions on a path to a solution with 8 to 13 queens left. On boards 12 to
16 that held for 36 of 54 such decisions, and for the first choice alone in
46. The prompt asks for the value most likely to lead to a solution and
does not name LCV.

The replay asked 24 decisions at high effort. Two lay on the path of
nqueens20. The other 22 lay inside the dead ends of the three other boards,
where no ordering can help, and took 77338 of the 90441 high-effort output
tokens. One of them, with 10 queens left, ran to the cap of 16384 tokens
without an ordering.

### Expectations against outcomes

Medium effort. Expected none or one board of four at or below the random
median; one was.

Re-ask. Expected an ordering for every position in the band or all but one;
all 3 had one. Expected a live first choice in at least 85% with 8 or 9
queens left; 2 of 2 were, and 3 of 3 with the new decision the replay met.
Expected no gain over LCV's value with 10 left; the one position there had
both alive, though high effort chose another value after 10037 tokens.
Expected quick answers with 11 left, under 2000 tokens at the median, and no
gain over LCV's value. The second half held, 1 alive of 4 like LCV's value.
The first did not: the four replies used 1056, 1216, 5017 and 8369 tokens.
The model does not always stop early there. When it goes on, it still ends
at LCV's value.

Replay. Expected one or two boards of four at or below the random median;
one was, the outcome the forecast gave 42%. Expected every failing replay to
have its first wrong choice with 10 or more queens left; all three have it
at 11, in a medium reply that the replay repeats.

By the names fixed in advance the rule does not hold on new boards and the
account does. The account's test rests on few decisions here, three with 8
or 9 queens left. Board by board the forecast was wrong: it gave nqueens17
the best chance, 0.49, and nqueens20 the worst, 0.18.

Cost. Expected $2.40 to $2.90; billed $2.14.

### Limits of the held-out runs

One medium search on each of four boards, and one replay of each. High
effort with 11 queens left was measured on four positions and with one
token cap. A higher effort setting or a larger cap was not tried there. Run
F later asked 35 positions (see "High effort above the band").

## Finishing the abandoned searches

### Why

The protocol asks how the model's ordering compares with static and LCV
ordering as well as with random. Seven medium searches were abandoned at 60
decisions. Their lower bounds place them above the random median, but in
nine comparisons with static or LCV the bound is still below the baseline
and the comparison is open.

### What is fixed

The three medium runs are searched again from their own stored replies with
the limit raised: 250 decisions on boards 12 to 16 and 500 on boards 17 to
20. The first 60 decisions of each search are replayed and the rest are new
calls at medium effort. Searches that had finished are replayed whole and
must come out as before.

### What the account forecasts

If the model goes on answering with LCV's ordering above 7 queens left and a
live value below, the seven searches end as follows. A rehearsal with the
account standing in for the model, run through the same commands, gives
these totals.

| run | board | bound so far | forecast total | decisions | static | LCV |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| e5_large | nqueens14 | 216 | 216 | 127 | 861 | 85 |
| e5_large | nqueens16 | 94 | 103 | 73 | 4362 | 1150 |
| e5_large_r2 | nqueens12 | 119 | 119 | 69 | 99 | 121 |
| e5_large_r2 | nqueens13 | 284 | 284 | 130 | 41 | 288 |
| e5_held | nqueens17 | 355 | 636 | 340 | 2471 | 318 |
| e5_held | nqueens18 | 485 | 519 | 295 | 17607 | 70 |
| e5_held | nqueens19 | 254 | 291 | 175 | 1097 | 2456 |

The forecast needs 789 new calls. Only 30 of them are at positions where a
candidate is still alive. The other 759 lie inside dead ends, where no
ordering changes the count. The solver cannot tell that it is in one, so
the model is asked all the same.

### How firm the forecast is

The model does not follow the account exactly. In the three runs it put
LCV's first value first at 21 of 26 risky decisions with 8 or more queens
left, and a live value first at 19 of 20 with 7 or fewer. A stand-in that
errs at those two rates was run 2000 times from each search's stored
replies. Every continuation finished within its limit.

| run | board | forecast | 10% to 90% of stand-in totals |
| --- | --- | ---: | ---: |
| e5_large | nqueens14 | 216 | 216 to 242 |
| e5_large | nqueens16 | 103 | 94 to 103 |
| e5_large_r2 | nqueens12 | 119 | 119 to 119 |
| e5_large_r2 | nqueens13 | 284 | 284 to 297 |
| e5_held | nqueens17 | 636 | 634 to 636 |
| e5_held | nqueens18 | 519 | 519 to 549 |
| e5_held | nqueens19 | 291 | 286 to 312 |

### Expectations recorded before execution

All seven searches finish within their limits, and at least six end within
10% of the forecast total (98% of stand-in runs).

Seven of the nine open comparisons come out as better; they did in every
stand-in run. The other two are against LCV and are narrow. nqueens12 has to
finish with at most 1 backtrack beyond the 119 it already owes (95% of
stand-in runs), and nqueens13 with at most 3 beyond its 284 (77%). All nine
come out as better in 74% of stand-in runs. Over the 17 medium searches that
would make 14 better than static and 3 worse, and 11 better than LCV, 1 tied
and 5 worse.

A search that ends far from its forecast shows a place where medium effort
is not LCV's ordering above 7 queens left.

Cost. A medium call has cost $0.0044 so far (357 input and 366 output
tokens). The forecast's 789 new calls come to about $3.45, and the largest
of the stand-in runs, 878 calls, to about $3.84. The limits allow at most
2080 calls, about $9.10.

### Run

```sh
python -m csp.experiments.e5_llm_order --provider openai --model <id> \
    --sizes 12,13,14,15,16 --random-seeds 300 --max-calls 250 \
    --max-tokens 8192 --timeout 900 --workers 5 \
    --replay-from results/e5_large --output results/e5_large_full

python -m csp.experiments.e5_llm_order --provider openai --model <id> \
    --sizes 12,13,14,15,16 --random-seeds 300 --max-calls 250 \
    --max-tokens 8192 --timeout 900 --workers 5 \
    --replay-from results/e5_large_r2 --output results/e5_large_r2_full

python -m csp.experiments.e5_llm_order --provider openai --model <id> \
    --sizes 17,18,19,20 --random-seeds 300 --max-calls 500 \
    --max-tokens 8192 --timeout 900 --workers 4 \
    --replay-from results/e5_held --output results/e5_held_full

python -m csp.experiments.e5_rescore results/e5_large_full \
    results/e5_large_r2_full results/e5_held_full
```

### Results

Run on 2026-12-05. All 14 searches finished. The seven that had finished
before came out as before, and all 699 earlier decisions were repeated with
the same ordering.

| run | board | bound so far | forecast | measured | decisions | new calls |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| e5_large | nqueens14 | 216 | 216 | 216 | 127 | 67 |
| e5_large | nqueens16 | 94 | 103 | 94 | 68 | 8 |
| e5_large_r2 | nqueens12 | 119 | 119 | 119 | 69 | 9 |
| e5_large_r2 | nqueens13 | 284 | 284 | 297 | 134 | 74 |
| e5_held | nqueens17 | 355 | 636 | 576 | 313 | 253 |
| e5_held | nqueens18 | 485 | 519 | 500 | 282 | 222 |
| e5_held | nqueens19 | 254 | 291 | 254 | 155 | 95 |

The 728 new calls were billed at 235828 input and 245057 output tokens,
$2.92. Of them 698 were made inside dead ends and 30 at risky decisions.

Of the nine comparisons that were open, eight came out as better and one as
worse: nqueens13 took 13 more backtracks after a wrong first choice with 7
queens left and ended at 297 against LCV's 288. Over the 17 medium searches
that makes 14 better than static and 3 worse, 10 better than LCV, 1 tied
and 6 worse, and 6 below the random median and 11 above it.

The 30 new risky decisions:

| queens left | decisions | model's first alive | LCV's first alive | chance |
| --- | ---: | ---: | ---: | ---: |
| 8 to 10 | 13 | 11 | 5 | 4.4 |
| 4 to 7 | 17 | 16 | 13 | 7.5 |

### Expectations against outcomes

All seven searches finished within their limits, as expected. Six of the
seven ended within 10% of the forecast, where at least six were expected;
nqueens19 ended 13% below it.

The seven comparisons expected to come out as better did. Of the two narrow
ones, nqueens12 held at 119 against LCV's 121 and nqueens13 did not. Eight
of nine is the outcome the stand-in gave 25%.

The stand-in was too pessimistic on the held-out boards. The three searches
ended at 576, 500 and 254 backtracks, below its ranges of 634 to 636, 519 to
549 and 286 to 312. After their first dead end they met nine risky
decisions with 8 to 10 queens left. The model's first choice was alive in 7
of them, and its ordering was LCV's in 2.

Cost. Expected 769 to 815 new calls and about $3.45; the run made 728 and
billed $2.92.

### What the finished searches change

Until this run, seven of the 14 searches on boards of 12 to 20 stopped
inside the dead end that their first wrong choice opened. Their record held
that wrong choice and nothing after it, so rates read off those records
counted wrong choices too often. With every search finished, each risky
decision on the way to a solution is counted once:

| queens left | risky decisions | model's first alive | LCV's first alive | chance |
| --- | ---: | ---: | ---: | ---: |
| 11 | 4 | 1 | 1 | 2.2 |
| 10 | 7 | 5 | 4 | 3.8 |
| 9 | 14 | 5 | 3 | 5.8 |
| 8 | 14 | 11 | 5 | 5.5 |
| 7 | 13 | 11 | 10 | 6.1 |
| 6 | 6 | 6 | 4 | 2.5 |
| 2 to 5 | 18 | 18 | 15 | 8.2 |

With 8 or fewer queens left the first choice was alive 46 times in 51, and
with 9 or more 11 times in 25 (Fisher's exact test, p = 0.00003). The limit
at medium effort is 8 queens left, where E6 had put it on boards up to 12,
and not 7 as the two sections above have it. With 8 left the model's first
choice was alive 11 times in 14 and LCV's 5 times. With 9 or more it was no
better than chance and never worse than LCV on the same decision.

The change is one of degree. No single horizon reproduces the seven
outcomes: the account gives 216, 94, 119, 284, 634, 516 and 286 with a
horizon of 8, and 216, 94, 119, 284, 576, 485 and 286 with 9.

Where the backtracks come from. The 14 searches made 19 wrong first choices
on the way to their solutions, and those account for all 2412 backtracks.
The 14 made with 9 or more queens left account for 2317 of them, the 3 with
8 left for 73, and the 2 with 7 or fewer for 22.

What a search costs. The 14 searches put 1427 decisions to the model, 9 to
313 each. A search cost $0.26 and 6.5 minutes of model time at the median
and $1.30 and 28 minutes at most, against one or two milliseconds for a
random order on the same board. 1273 of the 1427 decisions were made inside
dead ends. The solver cannot tell that it is in one, and no answer there
changes the search.

Against random ordering. Each search can be ranked among the 300
random-order searches on its board. The 14 ranks average 0.725, and 11 of
them are above 0.78. If a model-ordered search were one more random-order
search, a mean that high would come up in 0.14% of draws. LCV ranks 0.80 on
average over the nine boards and the canonical order 0.95, so the model at
medium effort lies between a random order and LCV.

### Limits of the finished searches

One continuation per search. The first 60 decisions of each are the replies
of the earlier run, so the seven continued searches are not new draws. The
four abandoned high-effort replays, nqueens14 in the follow-up and
nqueens17 to nqueens19 on the held-out boards, were not continued, and
their cells in the summary table stay open.

## Closing the remaining gaps

### What was still open

After the runs above these questions had no measured answer.

| question | answered by |
| --- | --- |
| Is one search per board a fair picture of the model's ordering? | repeated searches, run A |
| Do the open cells of the high-effort rule come out better or worse? | finishing the four replays, run B |
| What does high effort buy on positions that were not picked for medium's mistakes? | re-asking every risky position of the finished searches, run C |
| Why does the model's answer look like LCV's, and why does that hurt? | the logs and the boards, no model call |
| Are the five answers to one E4 instance consistent? | the logs, no model call |
| Is an "unsatisfiable" verdict a proof or a guess? | satisfiable twins, run D |
| Does answering alone get worse beyond 64 variables? | 96 and 128 variables, run E |

### Answered from the logs: E4

The errors are not attached to instances. Of the 30 `scale` instances, 22
were answered right five times in five, 6 drew one wrong answer and 2 drew
two. No instance has a wrong majority, so the majority of five answers is
right on all 30 where single calls are right 140 times in 150. The model is
inconsistent at these sizes, not consistently wrong.

The ten errors are of two kinds. Four are a quick "unsatisfiable" for a
graph that has a colouring: three of them used 125, 275 and 289 output
tokens, fewer than the median right answer at their size, and one used 4026.
Six are an assignment that breaks exactly one pair, given after 690 to 2592
tokens. The checker rejects those six. Nothing short of a complete search
contradicts the other four, and they are 4 of the 75 "unsatisfiable"
verdicts.

How hard an instance is for a solver does not predict an error. Within each
size, the rank of an instance by the backtracks MRV with forward checking
needs correlates with its wrong answers at r = -0.17 over the 24 instances
of 24 variables or more. `sc48_105_s5` needs 2152 backtracks and was
answered right five times; `sc24_50_s3` needs 2 and was answered wrong once.

The token cap was not in the way: the largest reply used 5911 of 16384
tokens.

A correct "unsatisfiable" came with little reasoning at every size:

| variables | correct "unsatisfiable" | median reasoning tokens | MAC backtracks of the three graphs |
| ---: | ---: | ---: | --- |
| 16 | 15 | 129 | 4, 4, 4 |
| 24 | 15 | 98 | 4, 4, 58 |
| 32 | 13 | 181 | 4, 4, 10 |
| 48 | 15 | 512 | 4, 22, 34 |
| 64 | 13 | 250 | 70, 154, 304 |

Where a solver refutes a graph in four backtracks a short argument can be a
proof. At 64 variables it cannot be: the solver needs 70 to 304 backtracks
with full propagation and the verdict came after 250 tokens. The log cannot
say whether those verdicts were reasoned or guessed. Run D asks. (That
reading was wrong. Each of these graphs holds a small uncolourable subgraph,
and a few hundred tokens are enough to show one; see the results below.)

### Answered from the logs and the boards: E5

The model's answer high in the tree is LCV's ordering and no other simple
rule. Over the 92 decisions with 10 or more queens left:

| ordering | same first value | same whole ordering | rank agreement |
| --- | ---: | ---: | ---: |
| LCV | 82% | 67% | 0.81 |
| canonical, ascending | 28% | 2% | 0.11 |
| descending | 22% | 0% | -0.11 |
| middle rows first | 17% | 11% | -0.06 |
| edge rows first | 37% | 0% | 0.11 |

The prompt never names LCV. It lists the domains of the unassigned
variables, and least-constraining-value is the textbook answer to the
question it asks.

Whether the model's first choice is alive then follows LCV's. At the 25
risky decisions with 9 or more queens left, LCV's first value was alive in 8
and the model's first choice was alive in all 8; it was dead in 17 and the
model's was alive in 3.

LCV is a good guess from a typical position and a poor one along its own
path. On 300 random live paths per board, boards 12 to 20, LCV's first value
is alive at 62.3% of the 3845 risky decisions with 9 or more queens left,
against 52.2% for a random candidate. Now follow LCV itself: from every
first row of every board, take LCV's first live value at each step. Those
144 descents meet 340 risky decisions with 9 or more queens left, 2.36 per
descent against 1.42 on a random live path, and LCV's first value is alive
at 43.8% of them, below the 47.4% of a random candidate. Following LCV
leads to positions where LCV fails. The model's own rate there, 11 of 25, is
the same 44%.

That explains the ranking against random orders. LCV as an ordering ranks
at the 80th percentile of random orders on these boards. The model copies it
high in the tree, repairs the choices near the bottom, and ranks at the
72nd. (The rate is the smaller part of it. How many such decisions the path
meets and what a dead value costs there matter more; see "What the runs
change".)

The model is steady where it copies and where it computes, and unsteady in
between. Two independent medium runs asked the same position 102 times. They
gave the same first value 84 times: 17 of 19 with 10 or more queens left,
65 of 76 with 7 or fewer, and 2 of 7 with 8 or 9. Of the five risky
positions with 8 or 9 left, three got a live first choice in one run and a
dead one in the other, and two a dead one in both.

The token cap was not in the way here either. A medium reply used 203
output tokens at the median and 5545 at most, of 8192.

### Sparing the dead ends

Nine decisions in ten of a search lie inside dead ends. Every value is tried
there and every one fails, so the search does the same work in any order,
and the model's answer cannot change a count. `e5_llm_order
--spare-dead-ends` does not put those decisions to the model. Whether a
candidate can still reach a solution is decided by the solver, and the model
is never shown it.

The 14 finished searches were replayed in this mode from their stored
replies. All 14 came out with the same backtracks, assignments, constraint
checks and pruned values, with no model call: 154 decisions asked and 1273
spared, where the searches that asked everywhere had put 1427. The 154
replies had cost $1.23 of the $5.98. A search costs $0.05 to $0.15 and one
to three minutes in this mode.

Three checks guard the mode. `e5_rescore --self-check` compares the rule
with the exact counter on 1230 candidates. `e5_rescore` checks that no
spared decision had a live candidate and that asked and spared decisions add
up to what a search that asks everywhere needs. `e45_audit` checks every
spared decision with a search of its own. A rule that calls a live position
dead, a log edited to hide a question and a log with a spared decision
removed were each tried, and each was caught.

What the mode does not measure is the cost of asking everywhere. The 14
searches above measured that.

### Runs A to E

A. Repeated searches. Eight runs of boards 12 to 20 at medium effort with
dead ends spared, each run with its own reply store, so 72 independent
searches. With the 14 already run every board of 12 to 16 has ten searches
and every board of 17 to 20 has nine.

B. The four abandoned high-effort replays, run again from their stored
replies with dead ends spared. The questions inside the dead ends are not
asked, so the limit of 8 high-effort decisions is no longer used up there
and the decisions with 8 to 10 queens left after a dead end go to high
effort, as the rule intends.

C. Every risky decision that the 14 finished medium searches met with 8 to
11 queens left, 34 distinct positions, asked once at high effort with no
search. The earlier re-asks took their positions from searches that had
stopped at their first wrong choice, which favours positions where medium
fails. These 34 are every risky position on the way to a solution.

D. Satisfiable twins. Each of 13 unsatisfiable `scale` graphs without one
edge, the first in listed order whose removal makes the graph 3-colourable;
two graphs have no such edge. A twin differs from a graph the model calls
unsatisfiable by one line of the prompt. Five calls each at the settings of
`scale`.

E. `xl`: 96 and 128 variables at 213 and 286 edges, three satisfiable and
three unsatisfiable graphs each, chosen by the rule of `scale` (seeds 0 to
119 scanned; 62 of 118 and 57 of 115 K4-free graphs satisfiable). Five
calls each at the settings of `scale`.

### Expectations recorded before execution

A. Two stand-ins were run 4000 times per board. The first puts a live value
first at the measured rate for the number of queens left (11 of 25, 11 of
14, 35 of 37). The second makes that rate depend on whether LCV's first
value is alive. For 72 searches they give a mean rank among random orders
of 0.75 (5% to 95%: 0.69 to 0.81) and 0.66 (0.61 to 0.70), 8 and 11 searches
with no backtrack, and 14 and 24 at or below the random median. Expected: a
mean rank between 0.60 and 0.81, which a rank test puts beyond a random
order at p < 0.01; 4 to 15 searches with no backtrack; at most 28 at or
below their board's random median; and on at least 6 boards of 9 a median
search above the random median. Neither stand-in is trusted for a single
board: the second puts nqueens16 at a median of 1119 backtracks where the
two searches run ended at 94 and 0. A mean rank below 0.56 would mean the
14 searches gave too dark a picture.

B. All four finish. Each ends at or above the dead end it has already
entered, which no later answer removes: 216, 355, 485 and 254 backtracks.
The four comparisons with static that are open come out as better, and
nqueens19 as better than LCV. All four stay above the random median.

C. With 8 or 9 queens left, a live first choice at 20 or more of the 23
positions, where the medium searches had 16 of their 28 asks alive. With 10
left no clear gain over medium's 5 of 7. With 11 left LCV's value at 3 or 4
of the 4 positions and a live first choice at 1 or 2. Median output tokens
of 2000 to 4000 at 8 and 10 left and near 9000 at 9.

D. If "unsatisfiable" is said after a search that failed, the twins should
draw it far more often than ordinary satisfiable graphs of the same sizes,
which drew it 4 times in 75. Expected: at least 8 of 65 calls, most of them
at 48 and 64 variables. Fewer than 5 would mean the verdicts on the
originals were better founded than their token counts suggest.

E. Accuracy keeps falling: at least 5 wrong calls of 30 at each size, where
64 variables had 5. The majority of five is expected to be wrong on at
least one instance, which has not happened up to 64. Median output tokens
on satisfiable graphs near 3500 and 4600, and no reply cut off.

Cost. A: about 815 calls and $6.50. B: under $1. C: about $1.70, at most
$5.60 if every reply runs to its cap. D: about $1. E: about $2. Together
about $12.

### Run

```sh
for i in 1 2 3 4 5 6 7 8; do
  python -m csp.experiments.e5_llm_order --provider openai --model <id> \
      --sizes 12,13,14,15,16,17,18,19,20 --random-seeds 300 \
      --max-calls 30 --max-tokens 8192 --timeout 900 --workers 9 \
      --spare-dead-ends --output results/e5_rep$i
done

python -m csp.experiments.e5_llm_order --provider openai --model <id> \
    --sizes 12,13,14,15,16 --random-seeds 300 --max-calls 30 \
    --max-tokens 8192 --effort-top high --top-band 8-10 \
    --max-tokens-top 16384 --max-top-calls 8 --timeout 900 --workers 5 \
    --spare-dead-ends --replay-from results/e5_top_r1 results/e5_large_full \
    --output results/e5_top_r1_full
python -m csp.experiments.e5_llm_order --provider openai --model <id> \
    --sizes 17,18,19,20 --random-seeds 300 --max-calls 30 \
    --max-tokens 8192 --effort-top high --top-band 8-10 \
    --max-tokens-top 16384 --max-top-calls 8 --timeout 900 --workers 4 \
    --spare-dead-ends --replay-from results/e5_held_top results/e5_held_full \
    --output results/e5_held_top_full

python -m csp.experiments.e5_reask results/e5_large_full \
    results/e5_large_r2_full results/e5_held_full \
    --provider openai --model <id> --max-tokens 8192 --effort-top high \
    --top-band 8-11 --max-tokens-top 16384 --timeout 900 --workers 6 \
    --output results/e5_full_reask_high

python -m csp.experiments.e4_llm_direct --provider openai --model <id> \
    --family twin --repeats 5 --workers 6 --max-tokens 16384 --timeout 600 \
    --output results/e4_twin
python -m csp.experiments.e4_llm_direct --provider openai --model <id> \
    --family xl --repeats 5 --workers 6 --max-tokens 16384 --timeout 600 \
    --output results/e4_xl

python -m csp.experiments.e5_rescore results/e5_large_full \
    results/e5_large_r2_full results/e5_held_full results/e5_rep{1..8}
```

### Results

Run on 2026-12-06. The audit passed on every folder afterwards.

A. All 72 searches finished. With the 14 run before, by board:

| board | searches | no backtrack | median | least | most | random median | at or below it | mean rank |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| nqueens12 | 10 | 1 | 92 | 0 | 119 | 18 | 1 | 0.80 |
| nqueens13 | 10 | 8 | 0 | 0 | 297 | 18 | 8 | 0.23 |
| nqueens14 | 10 | 0 | 216 | 58 | 252 | 23 | 0 | 0.91 |
| nqueens15 | 10 | 6 | 0 | 0 | 120 | 21 | 6 | 0.34 |
| nqueens16 | 10 | 2 | 94 | 0 | 152 | 30 | 3 | 0.60 |
| nqueens17 | 9 | 1 | 195 | 0 | 634 | 28 | 1 | 0.77 |
| nqueens18 | 9 | 0 | 376 | 46 | 994 | 35.5 | 0 | 0.81 |
| nqueens19 | 9 | 0 | 1724 | 66 | 4516 | 36 | 0 | 0.88 |
| nqueens20 | 9 | 1 | 33 | 0 | 615 | 35 | 5 | 0.61 |

The 72 new searches rank at 0.643 among the random orders of their boards on
average. 17 needed no backtrack and 21 were at or below their board's random
median. Over all 86 the mean rank is 0.656, 19 needed no backtrack, 24 were
at or below the random median, and 52 needed more backtracks than at least
78% of random orders. Searches that were one more random order each reached
that mean rank in none of 100000 draws. In every search the dead ends
account for every backtrack, and the decisions asked and spared add up to
those a search that asks everywhere needs: 847 asked and 12131 spared.
Billed: 847 calls, $6.87.

B. All four searches finished, each at the dead end it had already entered:
216, 355, 485 and 254 backtracks. The 11 decisions with 8 to 10 queens left
that they met afterwards went to high effort, and all 11 put a live value
first. One of them is the nqueens17 decision that medium effort had got
wrong at a cost of 221 backtracks; at high effort it took 14872 output
tokens. Billed: 11 calls, $0.52.

C. The 34 positions, each asked once at high effort:

| queens left | positions | high: first alive | medium asks | medium: first alive | LCV's first alive | chance | high: LCV's value |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 11 | 4 | 1 | 4 | 1 | 1 | 2.2 | 4 |
| 10 | 7 | 6 | 7 | 5 | 4 | 3.8 | 5 |
| 9 | 11 | 8 | 14 | 5 | 3 | 4.2 | 5 |
| 8 | 12 | 12 | 14 | 11 | 5 | 4.5 | 5 |

With 8 or 9 queens left high effort was alive at 20 of 23 positions and
medium at 16 of 28 asks (Fisher's exact test, p = 0.030). Position by
position, high effort was alive where medium was not at 6 and the reverse
at none (exact McNemar, p = 0.031). At the 7 positions where high effort
still put a dead value first it was LCV's value 6 times, 5 of them after
fewer than 1600 output tokens. Median output tokens were 1976, 3284, 6375
and 1311 at 8, 9, 10 and 11 left. Billed: $1.33.

D. The 13 twins, 65 calls: a valid colouring in 62, "unsatisfiable" in 2, an
assignment that breaks one pair in 1. For the 13 originals the model had
said "unsatisfiable" in 61 of 65 calls. No twin has a wrong majority.
Billed: $0.74.

E.

| variables | calls | right | wrong answer | no answer | satisfiable: valid | unsatisfiable: said so | median tokens, satisfiable | unsatisfiable |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 64, from scale | 30 | 25 | 5 | 0 | 12 of 15 | 13 of 15 | 2303 | 333 |
| 96 | 30 | 29 | 1 | 0 | 14 of 15 | 15 of 15 | 4406 | 4526 |
| 128 | 30 | 18 | 4 | 8 | 8 of 15 | 10 of 15 | 7848 | 8392 |

The eight replies with no answer used the whole allowance of 16384 tokens on
reasoning: all five calls on `xl128_286_s2` and three of the five on
`xl128_286_s9`. Those two instances have no right majority. The five wrong
answers are four assignments that break one or two pairs and one
"unsatisfiable". Billed: $5.08.

### Expectations against outcomes

A. The mean rank, 0.643, is inside the expected 0.60 to 0.81, and the rank
test is far beyond p < 0.01. At most 28 searches at or below the random
median were expected and 21 were. At least 6 boards with a median search
above the random median were expected and 6 are. One expectation failed: 4
to 15 searches with no backtrack were expected and 17 came, 13 of them on
nqueens13 and nqueens15. The 14 earlier searches, at 0.725, gave a somewhat
darker picture than these 72.

B. As expected in every part.

C. As expected for the first choices: 20 of 23 with 8 or 9 left, no clear
gain with 10, LCV's value at all four positions with 11. The token forecast
was wrong with 9 and 10 left: 3284 and 6375 where about 9000 and 2000 to
4000 were expected.

D. Wrong. At least 8 "unsatisfiable" verdicts in 65 were expected and 2
came. The expectation named this outcome in advance: fewer than 5 means the
verdicts on the originals were better founded than their token counts
suggested.

E. Wrong at 96 variables, where at least 5 wrong calls were expected and 1
came. At 128 there were 4 wrong answers and 8 replies without one. A wrong
majority was expected on at least one instance; two instances have no right
majority, through replies that never came. Tokens were underestimated, 4406
and 7848 on satisfiable graphs where 3500 and 4600 were expected, and no
cut-off had been expected.

Cost. $14.54 against about $12. E alone cost $5.08 against $2.

### What the runs change

E5. One or two searches per board had hidden how much the result depends on
the board. On nqueens13 the model needs no backtrack in 8 searches of 10,
and on nqueens14 it needs 58 to 252 in every one. The verdict stands: the
searches rank well above the middle of the random orders, and on 6 boards of
9 the median search needs more backtracks than the median random order.

Corrected on 2026-12-07. This section, the brief and the protocol first said
7 boards. Seven is the number of boards whose mean rank is above 0.5. By the
median search it is 6: on nqueens20 the median search needs 33 backtracks and
the median random order 35. The table above was right throughout and the
sentences did not follow it. Drawing the figure from the logs showed the
difference.

The limit holds with six times the data. Over the 86 searches:

| queens left | risky decisions | model's first alive | LCV's first alive | chance |
| --- | ---: | ---: | ---: | ---: |
| 12 or more | 14 | 9 | 9 | 10.4 |
| 11 | 33 | 15 | 14 | 17.8 |
| 10 | 51 | 23 | 20 | 24.1 |
| 9 | 83 | 42 | 24 | 35.8 |
| 8 | 79 | 69 | 22 | 29.5 |
| 7 | 80 | 76 | 60 | 34.5 |
| 6 | 58 | 58 | 31 | 23.8 |
| 2 to 5 | 100 | 100 | 85 | 46.3 |

With 9 or more queens left the first choice was alive 89 times in 181, where
chance expects 88.1. With 8 left it was alive 69 times in 79, and with 7 or
fewer 234 times in 238. These are 498 decisions at 285 distinct positions,
because searches of one board share their opening.

High in the tree the answer is LCV's, and so is the mistake. The first value
was LCV's at 82% of the 592 decisions with 10 or more queens left. With 9 or
more left, where LCV's first value was alive (67 decisions) the model's was
alive 65 times, and where it was dead (114) 24 times. Of the 67 searches
that made a wrong first choice, the first one was LCV's value in 62 and came
with 9 or more queens left in 66. It recurs: nine of the ten searches of
nqueens12 made the same first wrong choice, and eight of the ten of
nqueens14. Asked nine times, the position after rows 5, 0, 11 on the
12-board drew LCV's dead value nine times. The 92 wrong first choices made
with 9 or more queens left account for 26637 of the 26832 backtracks.

Why the searches are worse than random ones although the first choice high
in the tree is alive as often as a random pick. Per search, the 86
model-ordered searches against 2700 random-order searches counted the same
way:

| | model | random order |
| --- | ---: | ---: |
| risky decisions met with 9 or more queens left | 2.10 | 1.42 |
| dead values tried there | 2.09 | 1.14 |
| backtracks for each of them | 148 | 57 |
| backtracks from 9 or more queens left | 310 | 64 |
| dead values tried with 8 or fewer left | 0.23 | 2.79 |
| backtracks from 8 or fewer left | 2 | 12 |
| backtracks, mean | 312 | 76 |
| backtracks, median | 93 | 26 |

The model's path is LCV's. It meets more risky decisions high in the tree,
more dead values are tried at each, and each costs more than twice as much.
At a given position LCV's first value costs no more than another dead
candidate when it is dead (84 backtracks against 83 on random live paths),
so the cost belongs to the positions the path leads to and not to the value
picked there. The gap widens with the board: on boards of 12 to 16 the model
tries 1.12 dead values a search with 9 or more queens left at 76 backtracks
each, and on boards of 17 to 20 it tries 3.44 at 180 each, where a random
order tries 0.75 at 53 and 1.63 at 59.

Where the first wrong choice sits decides what the high-effort rule can
repair. On boards of 12 to 16 it came with 8 to 10 queens left in all 33
searches that made one. On boards of 17 to 20 it came with 11 or more in 19
of 34, above the band the rule asks at high effort.

High effort makes the model work a position out more often. It does not
change what the model returns when it does not. With 8 queens left it was
alive at every position, with 9 at 8 of 11 where medium had 5 of 14, and
with 11 it returned LCV's value like medium. The earlier re-asks, on
positions taken from searches that had stopped at a wrong choice, had put
high effort at 17 of 17 with 8 or 9 left. On positions not chosen that way
it is 20 of 23.

E4. An "unsatisfiable" verdict is not a guess. One edge decides whether
these graphs can be coloured, and the model's verdict follows it: 61 of 65
on the originals, 2 of 65 on the twins.

The model finds a contradiction, and what that costs depends on how large
the smallest one is. Each unsatisfiable graph was reduced to a minimal
uncolourable subgraph, the smallest of twelve deletion orders:

| variables | edges of the smallest uncolourable subgraph found | median output tokens of a correct "unsatisfiable" |
| ---: | --- | --- |
| 16 | 11, 11, 16 | 72 to 166 |
| 24 | 10, 11, 15 | 101 to 189 |
| 32 | 11, 11, 12 | 166 to 234 |
| 48 | 27, 28, 38 | 404 to 892 |
| 64 | 11, 16, 20 | 164 to 387 |
| 96 | 70, 79, 100 | 4035 to 10641 |
| 128 | 93, 130, 138 | 7485, 8007, none |

Tokens rise with the size of that subgraph (rank correlation 0.92 over the
20 graphs that drew a correct verdict) more than with the number of
variables (0.84); within `scale` it is 0.81 against 0.64. Up to 64 variables
every unsatisfiable graph holds an uncolourable subgraph of at most 38
edges, which is why a verdict there took a few hundred tokens. At 96 and 128
the smallest contradiction found has 70 to 138 edges, and the graph with the
largest, 138 edges, used up 16384 tokens five times in five.

Answering alone does not get worse smoothly with size. Calls that were not
right, of 30 on the graphs of `scale` and `xl`: 0, 1, 3, 1, 5, 1 and 12 at
16, 24, 32, 48, 64, 96 and 128 variables. Up to 96 variables the errors are
scattered single calls and no instance has a wrong majority. At 128 the
model reasons far longer, and 8 calls of 30 ended without an answer.

### Limits of runs A to E

Searches of one board are independent draws of the model's replies and not
of the position. They share their opening, and on some boards their first
mistake. Nine boards remain nine boards.

Run A did not ask inside dead ends. Its counts are those of a search that
asks everywhere; its cost is not. Asking everywhere would have taken 12978
decisions where 847 were put.

Run C asked each position once. Thirteen twins and six graphs per size are
small sets from one generator. The allowance of 16384 tokens was reached at
128 variables and a larger one was not tried, so the failures there measure
the allowance as much as the model.

### What stays outside

One model. The same runs with another `--provider` or `--model` would say
whether the limit of 8 queens and the LCV-like answer belong to this model.

One problem family for E5. Colouring cannot carry the question, for the
reason the protocol gives, and no second family with distinct values was
run.

A static variable order, one prompt for each experiment, and one token cap
for each effort. The cap was never reached in E5 at medium effort, and in E4
only at 128 variables.

## High effort above the band

### Why

Before run F the brief said that more reasoning helps one step up and no
further, and the second half rested on four positions. The high-effort runs
took their positions from the searches finished at the time, and those
searches had met four risky decisions with 11 or more queens left, one on
each board of 17 to 20, all with exactly 11. High effort was asked twice at
each, in the held-out re-ask and in run C, and returned LCV's value all
eight times. The value was alive at one position of the four.

That matters on the large boards. On boards of 17 to 20 the first wrong
choice of a medium search came with 11 or more queens left in 19 searches of
34. Those 19 choices sit on 13 positions, and 3 of the 13 have been put at
high effort. For the other 10 positions, and the 13 searches that went wrong
at them, nothing says whether more reasoning would have avoided the mistake.

The 72 searches of run A ran in the same batch as run C and could not supply
positions to it. With them the 86 medium searches met 35 distinct risky
positions with 11 or more queens left:

| queens left | positions | medium asks | first choice alive | LCV's value chosen | positions where LCV's value is alive | chance |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 13 | 3 | 4 | 3 | 4 | 2 | 2.6 |
| 12 | 8 | 10 | 6 | 10 | 5 | 5.5 |
| 11 | 24 | 33 | 15 | 32 | 10 | 13.0 |
| all | 35 | 47 | 24 | 46 | 17 | 21.1 |

Medium effort returned LCV's value in 46 asks of 47, after 735 output tokens
at the median and never more than 1651.

### Run F

All 35 positions, asked once each at high effort with no search, at the
settings of run C. Thirty-one have never been put at high effort: 20 with 11
queens left, 8 with 12 and 3 with 13. The other four are asked a third time.

### Expectations recorded before execution

The account says that above its reach the model returns LCV's ordering
whatever the effort. On the 31 new positions LCV's value is alive at 16 and
dead at 15, and chance gives 18.9. Expected: LCV's value first at 25 or more
of the 31; a live first choice at 13 to 19; a live first choice at no more
than 3 of the 15 positions where LCV's value is dead. Median output tokens
under 3000.

A live first choice at 23 or more of the 31 would mean that high effort
reaches above 10 queens left. "One step up" would then be too narrow, and
whether a wider band repairs boards of 17 to 20 would need a search to
answer. From 20 to 22 the run decides nothing.

This expectation is held less firmly than the earlier ones. It extends eight
replies at four positions.

Cost: about $1 at the token use of those eight replies, and at most $6 if
every reply ran to the cap of 16384 tokens.

### Run

```sh
python -m csp.experiments.e5_reask results/e5_large_full \
    results/e5_large_r2_full results/e5_held_full results/e5_rep{1..8} \
    --provider openai --model <id> --max-tokens 8192 --effort-top high \
    --top-band 11- --max-tokens-top 16384 --timeout 900 --workers 6 \
    --output results/e5_far_reask_high
```

### Results

`results/e5_far_reask_high`: 35 calls, 32 orderings, and 3 replies that used
all 16384 output tokens on reasoning and returned nothing. The 31 positions
not asked at high effort before:

| queens left | positions | orderings | high: first alive | high: LCV's value | medium: first alive | LCV's value alive | chance |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 13 | 3 | 3 | 2 | 3 | 2 | 2 | 2.6 |
| 12 | 8 | 8 | 5 | 8 | 5 | 5 | 5.5 |
| 11 | 20 | 17 | 12 | 14 | 10 | 9 | 10.8 |
| all | 31 | 28 | 19 | 25 | 17 | 16 | 18.9 |

Position by position, high effort was alive where medium was not at 2 and
the reverse at none.

Where LCV's value was alive, at 16 positions, high effort returned it every
time. Where it was dead, at 15, high effort put a live value first at 3, a
dead one at 9 and gave no ordering at 3. The 3 live ones are all on
nqueens19 with 11 queens left, each at a position with one live value in
six. Medium effort had found one of them too.

The length of the reply separates the cases. Sixteen replies used fewer than
2000 output tokens and all returned LCV's value, dead at 8. Fifteen used
more. At the 7 of those where LCV's value was dead the model returned it
once, found a live value 3 times, after 4297, 5139 and 14917 tokens, and
reached the cap 3 times.

Against the band, from run C:

| | 8 to 10 queens left | 11 to 13 queens left | Fisher's exact test |
| --- | ---: | ---: | ---: |
| replies that return LCV's value | 15 of 30 | 25 of 28 | p = 0.002 |
| first choice alive | 26 of 30 | 19 of 31 | p = 0.040 |
| live first choice where LCV's value is dead | 14 of 18 | 3 of 15 | p = 0.002 |
| replies under 2000 output tokens | 9 of 30 | 16 of 31 | |

The four positions asked before have now been asked three times each. On
nqueens17 and nqueens18 high effort returned LCV's dead value all three
times, and on nqueens20 its live value all three times. On nqueens19 it
returned the dead value twice and a live one the third time, after 8731
tokens.

Set against the searches. The medium searches put a dead value first 23
times with 11 or more queens left, at 17 positions, and those decisions cost
19379 of the 26832 backtracks of the 86 searches. Run F's reply at those
positions:

| run F's reply | positions | wrong choices of the searches | backtracks they cost |
| --- | ---: | ---: | ---: |
| a dead value | 11 | 15 | 15510 |
| no ordering | 3 | 5 | 3129 |
| a live value | 3 | 3 | 740 |

At 10 of the 11 positions with a dead value the reply took fewer than 1700
tokens. On boards of 17 to 20, of the 19 searches whose first wrong choice
came with 11 or more queens left, run F gave a live value at the position of
that choice for 1, a dead one for 13 and no ordering for 5.

Every first value and every count of live values was computed again with the
audit's own search, with no difference.

Output tokens: 175858, a median of 1807 on the 31 positions and of 3540 at
the 24 positions with 11 queens left. Eleven replies used 7000 or more. The
billed amount was not noted; at run C's price per output token it is about
$1.80.

### Expectations against outcomes

Every bound was met at its edge. LCV's value at 25 or more of the 31: 25. A
live first choice at 13 to 19: 19. At most 3 live first choices at the 15
positions where LCV's value is dead: 3. Median output tokens under 3000:
1807. By the rule set in advance the run supports "no further", one position
short of the range where it decides nothing.

Not foreseen: 3 replies ran to the cap without an ordering. The expectation
had no line for them, and they count as not alive. The cost was put at about
$1 and came to about $1.80, because a third of the replies reasoned for 7000
tokens or more.

The comparison with the searches' wrong choices was made after the run and
was not part of the expectation.

### What run F changes

"One step up" was close and "no further" was too strong. Above 10 queens
left high effort gives the answer medium gives at 25 positions of 31 and
gains 2 live first choices. It is not blind there: when it reasons for
thousands of tokens it finds that LCV's value is dead, and three times it
then found the one live value of six. It reasons that long at 7 of the 15
positions where LCV's value is dead, and 3 of those 7 replies ran out of
tokens.

For the large boards the answer no longer rests on four positions. By run
F's replies, a band reaching up to 13 queens left would have changed the
first wrong choice of 1 search in 19, and of 6 at most if every reply that
ran out of tokens had ended on a live value. Four fifths of the backtracks
that come from above the band, 15510 of 19379, come from positions where
high effort gave a complete answer and it was dead. The decisions the rule
cannot repair are the expensive ones: all 19379 are on boards of 17 to 20,
which needed 22399 backtracks in all.

### Limits of run F

One ask per position, and the one position asked three times changed its
answer on the third ask. The cap of 16384 output tokens ended 3 replies and
a larger one was not tried. The positions are those the medium searches met,
26 of the 31 on boards of 18 to 20, so they lie on LCV's path and are not a
sample of all positions that high in the tree. No search was run with a
wider band: what it would do is read off single decisions.

## Limitations

High effort above the band was measured by single asks at 35 positions and
with one token cap. No search was run with a wider band.

Nine or ten searches per board at medium effort, and one or two under the
high-effort rule. Searches of one board share their opening, so they vary
less than searches of different boards would, and there are nine boards.

The accounts describe behaviour seen from outside. The rates they use come
from E6's 95 risky decisions, and the limit of 8 queens was read off those
data, not predicted. The E5 searches put it in the same place: 303 of 317
with at most 8 queens left against 89 of 181 with more.

The token cap is part of the condition. A model given a larger allowance, or a
different effort, may place the limits elsewhere. At 128 variables the
allowance ended 8 of 30 direct answers.

The `scale` instances are easy for a solver: at most 304 backtracks for the
project solver on any of them. They measure what the model does unaided at a
given size, not how hard that size is. Their unsatisfiable halves each hold
an uncolourable subgraph of at most 38 edges; the graphs of `xl` do not.
