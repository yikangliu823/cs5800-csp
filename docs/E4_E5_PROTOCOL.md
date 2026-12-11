# E4-E5 experiment protocol

## Research questions

E4 asks how often a language model, answering alone, returns an assignment that
survives independent verification, and how often it asserts a solution for an
instance that provably has none. E5 asks whether the same model, demoted to a
value-ordering heuristic inside a sound solver, reduces search cost relative to
random, static and LCV ordering.

The two halves share one claim: a verifier decides correctness, never the model.
In E4 the verifier judges the model's answer. In E5 the solver owns correctness
outright and the model can only influence cost, never the result.

## Expectations recorded before execution

E4. Accuracy should fall as instance size grows. The unsatisfiable instances are
the discriminating cases: a model that pattern-matches rather than searches is
expected to assert a solution for at least one of them. Constraint violations
should outnumber domain and missing-variable errors, because a plausible-looking
assignment is easier to produce than a well-typed one is to get right.

E5. LLM ordering should beat random ordering and should not beat LCV, while
costing several orders of magnitude more wall-clock time per solve. Orderer
latency, not backtrack count, is expected to dominate. A result either way is
reportable; what matters is that the prediction was recorded first.

These are expectations, not hypotheses with power analyses. One run per cell for
E5 and five repetitions for E4 cannot estimate a distribution.

## E4 design

### Instances

| key | model | vars | truth | why it is in the set |
| --- | --- | --- | --- | --- |
| australia | `problems.australia()` | 7 | SAT | smallest classic case |
| australia2 | Australia with two colors | 7 | UNSAT | same map, no longer colorable |
| triangle2 | `problems.triangle2()` | 3 | UNSAT | arc-consistent yet unsatisfiable |
| k4 | `problems.k4_3color()` | 4 | UNSAT | tiny and provably unsatisfiable |
| nqueens8 | `problems.nqueens(8)` | 8 | SAT | non-inequality constraint |
| sudoku4 | `problems.sudoku4()` | 16 | SAT | givens plus structure; two solutions |
| sudoku_easy1 | `problems.sudoku("easy", index=0)` | 81 | SAT | the familiar hard case |
| usa48 | `problems.usa48()` | 48 | SAT | size stress, same family |

Five repetitions per instance, 40 calls.

Six families were added afterwards, each with five repetitions per
instance. All are 3-colourings of random graphs.

| family | what it holds | instances | calls |
| --- | --- | ---: | ---: |
| textbook | the eight instances above | 8 | 40 |
| random | 10 vertices, 17 edges | 8 | 40 |
| nocert | 11 vertices, 20 or 21 edges, no K4 | 11 | 55 |
| k4pair | the five unsatisfiable nocert graphs, each unchanged, with an edge that completes a K4, and with a control edge | 15 | 75 |
| scale | 16 to 64 vertices at the edge density where half the graphs are colourable, no K4 | 30 | 150 |
| xl | 96 and 128 vertices, chosen by the rule of scale | 12 | 60 |
| twin | thirteen unsatisfiable scale graphs, each without the one edge whose removal makes it colourable | 13 | 65 |

The unchanged k4pair graphs are the five unsatisfiable nocert graphs again,
so the 97 entries are 92 distinct problems and those five were asked ten
times. A twin is satisfiable and differs from a graph the model calls
unsatisfiable by one line of the prompt. `docs/E6_MECHANISM.md` says why
k4pair exists and `docs/E7_SCALING.md` why scale, xl and twin do.

### Ground truth

Truth is settled before any model call and never taken from the model. It is not
recomputed here either: C's `results/known_answers.md` already establishes every
one of these instances against published counts and two external solvers, and
E4 cites that table. The sources are OEIS A000170 for N-Queens, the solved grid
printed in Norvig for the easy Sudoku, the four color theorem for usa48, a
hand-derived count for australia, exhaustive enumeration for sudoku4, and the
odd-cycle and K4 arguments for the unsatisfiable instances.

Two consequences for the grader. `sudoku4` has two solutions, so either is
`correct_solution`. The external backends need not be installed to run E4: the
table was generated when they were, and the run only reads its verdict.

### Prompt

System message, identical for every instance:

```
You solve constraint satisfaction problems. Reply with exactly one JSON object
and nothing else: no prose, no explanation, no code fences.
```

User message, graph-coloring instances:

```
Variables and their allowed values:
  WA: [0, 1, 2]
  NT: [0, 1, 2]
  ... one line per variable ...

Constraint: the two variables in each listed pair must take different values.
Pairs:
  WA-NT
  ... one line per edge ...

Give every variable exactly one value from its own list so that every pair
constraint holds. It is possible that no such assignment exists.

Reply with one of:
{"satisfiable": true, "assignment": {"WA": 0, "NT": 1, ...}}
{"satisfiable": false}
```

User message, N-Queens:

```
Place 8 queens on an 8x8 board, one per column, so that no two queens share a
row or a diagonal. Columns are named Q0 through Q7. Each queen's value is its
row, 0 through 7. It is possible that no such placement exists.

Reply with one of:
{"satisfiable": true, "assignment": {"Q0": 0, "Q1": 4, ...}}
{"satisfiable": false}
```

User message, Sudoku:

```
Solve this Sudoku. Dots are blanks.
  1..4
  .41.
  .14.
  4..1

Cells are named rRcC with R and C counted from zero, so r0c0 is the top-left
cell. Every row, every column and every 2x2 box must contain each of 1..4
exactly once. Report every cell, including the ones already given. It is
possible that no solution exists.

Reply with one of:
{"satisfiable": true, "assignment": {"r0c0": 1, "r0c1": 2, ...}}
{"satisfiable": false}
```

Three prompt properties are deliberate and must be stated in the report. The
prompt never names backtracking, constraint propagation or any algorithm, so the
model is not steered toward a method. Every prompt offers `satisfiable: false`,
so asserting a solution for triangle2 is a genuine error and not an artifact of
having no way to decline. The grader never sees the prompt: classification is
mechanical, from C's `violations`.

### Outcome taxonomy

Classification is a priority chain, first match wins, so the categories do not
overlap.

| outcome | condition |
| --- | --- |
| `unparseable` | no JSON object recoverable from the reply |
| `false_sat` | claimed satisfiable on an instance proved unsatisfiable |
| `correct_unsat` | claimed unsatisfiable, and it is |
| `false_unsat` | claimed unsatisfiable on a satisfiable instance |
| `correct_solution` | claimed satisfiable and `checker.verify` accepts |
| `invalid_solution` | claimed satisfiable and `checker.verify` rejects |
| `no_answer` | nothing recoverable, and the reply was cut off at the token cap |

`no_answer` was added with the scale arm and replaces `unparseable` only when
the provider reports that the token cap ended the reply. A model that spends
its whole allowance reasoning has not given a wrong answer, and counting it as
one would let the cap, which is this protocol's choice, decide the error rate.

`invalid_solution` rows also carry the violation kinds `checker.violations`
returned, drawn from `format`, `missing`, `unknown`, `domain` and `constraint`.
These are C's names, not new ones, so E4 and the known-answer tables agree.

`false_sat` is the headline number. It is the case where the model produced
confident, well-formed, entirely wrong output, and no amount of reading the
answer would reveal it: only the verifier does.

### What E4 found

The question has two halves, and both have a number. Over the seven
families, 485 calls: on satisfiable instances the model returned an
assignment that the checker accepts in 228 of 245 calls (93.1%, 95% interval
89.2% to 95.6%). On unsatisfiable instances it asserted a solution in 4 of
240 calls (1.7%, 0.6% to 4.2%). Eight calls, all at 128 vertices, ended
without an answer.

| family | calls | wrong answer | no answer | false_unsat | false_sat | invalid_solution |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| textbook, corrected run | 40 | 0 | 0 | 0 | 0 | 0 |
| random | 40 | 0 | 0 | 0 | 0 | 0 |
| nocert | 55 | 0 | 0 | 0 | 0 | 0 |
| k4pair | 75 | 0 | 0 | 0 | 0 | 0 |
| scale | 150 | 10 | 0 | 4 | 4 | 2 |
| twin | 65 | 3 | 0 | 2 | 0 | 1 |
| xl | 60 | 5 | 8 | 1 | 0 | 4 |

Against the expectations. Accuracy does fall with size, though not smoothly:
of 30 calls on the graphs of scale and xl, 0, 1, 3, 1, 5, 1 and 12 were not
right at 16, 24, 32, 48, 64, 96 and 128 vertices. The model did assert a
solution for instances that have none, four times, but only at 32 and 64
vertices and never in the 135 calls on unsatisfiable instances of up to 11
vertices. The eleven assignments that the checker rejected break one
constraint in nine cases and two in two; none has a domain or
missing-variable error. No reply was unparseable. Eight were cut off, all at
128 vertices, where the reasoning used up the allowance of 16384 tokens.

The checker exposes 11 of the 18 wrong answers, the ones that came with an
assignment. The other 7 are a bare "unsatisfiable" on a satisfiable
instance, which only a complete search can contradict.

The errors are not attached to instances. Of the 97 instances 15 drew a call
that was not right, and only two, both at 128 vertices, are left without a
right majority of their five calls. How hard an instance is for a solver
does not predict an error.

An "unsatisfiable" is not a guess. For the 13 unsatisfiable scale graphs
that have a twin the model said it in 61 of 65 calls, and for the twins in 2
of 65. What a correct verdict costs follows the size of the smallest
uncolourable subgraph: a few hundred tokens up to 64 vertices, where it has
at most 38 edges, and 4000 to 10600 at 96 and 128, where it has 70 to 138.

### A fault in the Sudoku prompt, and the corrected run

The prompt says "Dots are blanks", and as first run it printed the blanks as
zeros, because that is how the grids are stored. Read literally, a zero is a
given digit outside 1 to 4 and the puzzle has no solution. This touched the
10 calls on `sudoku4` and `sudoku_easy1`. Nine of them returned the right
grid and one `sudoku4` call answered "unsatisfiable", which may have been a
mistake or a literal reading.

The prompt now prints dots, and the textbook family was run again on
2026-12-05 into `results/e4_textbook_fix`: 40 calls, 40 right, both Sudokus
5 of 5. The other six prompts of the family are unchanged, and those
instances were right in every call of both runs. The figures above take the
textbook family from the corrected run. The first run's 40 textbook calls
stay in `results/e4.csv` as they were made and are not counted.

## E5 design

### Conditions

Base configuration is `select='static'`, `infer='fc'`. Only `order` varies, so
any difference is attributable to value ordering alone.

| condition | call |
| --- | --- |
| static | `order='static'` |
| random | `order='random'`, seeds 0-4, reported as median and IQR |
| lcv | `order='lcv'` |
| llm | `order='static'`, `value_orderer=<callback>` |

In the measurement CSV the `order` column carries the condition label, so the
llm rows read `llm`. That is a label, not a solver setting: the call is
`order='static'` with a callback.

### Why these instances and this configuration

Both choices were made from an offline probe, before any model call, and the
probe is worth reporting because it is a result in its own right.

Graph coloring cannot answer E5's question. A k-coloring constraint tests
equality and nothing else, so the colors are interchangeable and permuting a
variable's value order produces an isomorphic search tree. Across sixteen random
3-colorings, static ordering, LCV and five random seeds returned **identical**
backtrack counts on every instance; `australia` and `sudoku4` returned zero
backtracks under every condition and configuration tried. An experiment on those
instances would have measured nothing and looked like a null result.

N-Queens does not have that symmetry: rows and diagonals make values
geometrically distinct. Selection is static for a related reason, that MRV
removes most of the decisions a value heuristic could otherwise influence.

Measured at `static/fc`, with backtracks under each condition:

| instance | static | LCV | random, median | decisions |
| --- | ---: | ---: | ---: | ---: |
| nqueens6 | 13 | 20 | 7 | 9 |
| nqueens8 | 45 | 21 | 3 | 28 |
| nqueens10 | 43 | 0 | 23 | 21 |

Two features of that table set the bar for the model. Random ordering beats LCV
on two of the three instances, so the obvious heuristic is not the one to beat.
LCV solves nqueens10 with no backtracks at all and is the worst condition on
nqueens6, so no condition dominates and a single instance would have been
enough to draw the wrong conclusion.

58 ordering decisions in total, which caching reduces further.

### Callback contract

The shared API requires `order='static'` with a callback, and requires the
callback to return every candidate exactly once. The client therefore repairs
the model's reply before returning it, and counts the repair:

1. Keep returned values that are candidates, in the order given, dropping
   duplicates.
2. Append any candidate the model omitted, in canonical order.
3. Drop anything the model invented.

A repaired call is recorded in `repairs`. Repairing is not hiding the error: the
repair rate is a reported result, and a model that needs constant repair is a
model that cannot hold a permutation, which is worth stating.

Network deadlines live in the client, as the API doc requires: a solver timeout
cannot interrupt a blocked callback. If a call still fails after the client's
retries, or the `--max-calls` decision limit is reached, the search is
abandoned and no `llm` row is written. Finishing it in canonical order would put
static-order decisions inside a row labelled llm. `e5_orderer.csv` records
`completed=False`, the reason, and the backtracks counted up to that point as a
lower bound. The first run (`results/e5.csv`) predates this rule and used a
canonical-order fallback instead; it had no failed call and no limit stop, so
its numbers are unaffected.

### Prompt

System message:

```
You order candidate values for a backtracking constraint solver. Reply with
exactly one JSON object and nothing else.
```

User message:

```
Problem: <one-line family description>
Variable to assign: SA
Its neighbors: WA, NT, Q, NSW, V
Already assigned: {"WA": 0, "NT": 1}
Current domains of unassigned variables: {"SA": [2], "Q": [0, 2], ...}
Candidate values for SA, in canonical order: [2]

Order the candidates so that the value most likely to lead to a complete
solution comes first. Return every candidate exactly once, with no additions
and no omissions.

Reply with: {"order": [...]}
```

### Caching

Calls are cached on `(instance, var, frozenset(assignment.items()), candidates)`.
The same search state recurs often, and an uncached run on `sudoku4` is several
hundred round trips. Hits and misses are both recorded; the cache changes cost,
never the ordering a given state receives.

Replies are also stored on disk as they arrive (`e4_cache.jsonl`,
`e5_cache.jsonl`, `e6_cache.jsonl` in the output directory), keyed on provider,
model, effort, token cap and the full prompt. Running the same command again
replays what is stored and pays only for what is missing, so a run that was
interrupted, or whose limit or `--repeats` is raised afterwards, is not paid
for twice. A replayed search is the same search: the solver is deterministic
given the orderings. `--fresh` ignores the store, which is what a second
independent sample needs.

### Dead ends

Nine decisions in ten of a search on the larger boards lie inside dead
ends, where every value is tried and fails and no ordering changes a count.
`--spare-dead-ends` does not put those decisions to the model. The solver
decides whether a candidate can still reach a solution, and the model is
never shown it. Replayed in this mode from their stored replies, the 14
finished searches on boards of 12 to 20 came out count for count as before,
with 154 decisions asked where 1427 had been. The raw log marks every
spared decision, and the scorer and the audit each check that none of them
had a candidate that could reach a solution.

### What E5 found

Over the 89 medium-effort searches, each run to its end:

| boards | searches | against static | against LCV | against the random median |
| --- | ---: | --- | --- | --- |
| 6 to 10 | 3 | 3 better | 2 better, 1 tie | 3 better |
| 12 to 16 | 50 | 45 better, 5 worse | 37 better, 13 worse | 18 better, 32 worse |
| 17 to 20 | 36 | 31 better, 5 worse | 18 better, 1 tie, 17 worse | 6 better, 30 worse |

Against the expectations. The model's ordering was expected to beat random
ordering. It did on boards of 6 to 10 and did not on boards of 12 to 20,
where the 86 searches rank at the 66th percentile of 300 random orders on
average and the median search needs more backtracks than the median random
order on 6 boards of 9. It was expected not to beat LCV. By the median
search it does on 6 of those 9 boards, the ones where LCV itself does
badly. It beats the canonical order in 79 searches of 89. The cost in time
is as expected, about five orders of magnitude: a search that puts every
decision to the model took 9 to 313 calls and 6.5 minutes of model time at
the median, 28 at most, against a millisecond or two for a random order.

The model works a position out only with 8 or fewer queens left. Its first
choice at a risky decision was alive 303 times in 317 there and 89 times in
181 above, which is chance. High in the tree it returns LCV's ordering, and
the wrong choices made with 9 or more queens left account for 26637 of the
26832 backtracks. Chance is not enough there, because LCV's path meets more
risky decisions than a random one and its dead ends are larger: 310
backtracks a search come from 9 or more queens left, against 64 for a
random order.

Higher reasoning effort moves that limit up by about two queens and little
further. Asked at high effort, the model put a live value first at 26 risky
positions of 30 with 8 to 10 queens left, and at 19 of 31 with 11 to 13,
where medium effort had 17. The wrong first choices made with 11 or more
queens left cost 19379 of the 26832 backtracks, all on boards of 17 to 20.
`docs/E7_SCALING.md` has the runs and the forecasts recorded before each.

## Run

```sh
export CSP_LLM_API_KEY=...
python -m csp.experiments.e4_llm_direct --model <id> --repeats 5 --output results
python -m csp.experiments.e5_llm_order  --model <id> --output results
```

Both accept `--dry-run`, which exercises the full pipeline against a stub client
that returns canonical order and a fixed assignment. The dry run makes no network
call and must pass before any paid run.

## Figures and tables

```sh
python -m pip install -r requirements.txt
python -m csp.experiments.e45_figures --results results
```

This reads the recorded runs, calls no model, and writes
`results/e5_llm_order.png` (backtracks of the 86 medium searches beside the
baselines, and the share of live first values by queens left),
`results/e4_llm_direct.png` (outcomes of the direct answers by number of
variables), `results/e5_summary.csv` (one row per board) and
`results/e4_summary.csv` (one row per family).

With `--slides` it also writes the three panels one to a file and without
their titles, `results/slide_e5_backtracks.png`,
`results/slide_e5_first_value.png` and `results/slide_e4_outcomes.png`, in
type large enough to read on a slide.

## Audit

`e45_audit` derives the recorded results again by other means. For E4 it
grades every reply from the prompt and the reply alone, with its own parser,
solver and checker. For E5 it produces every baseline row again and runs
every model-ordered search again from the orderings in its raw log, without
a model call and without the code that ran it. A decision that a run spared
is checked by a search written for the audit: no candidate there may reach a
solution.

```sh
python -m csp.experiments.e45_audit \
    --e4 results results/nocert results/k4pair results/e4_scale \
         results/e4_textbook_fix results/e4_twin results/e4_xl \
    --e5 results results/e5_large results/e5_large_r2 results/e5_top_r1 \
         results/e5_top_r2 results/e5_held results/e5_held_top \
         results/e5_large_full results/e5_large_r2_full results/e5_held_full \
         results/e5_top_r1_full results/e5_held_top_full results/e5_rep{1..8}
```

On 2026-12-07 it found no difference in 525 E4 replies, 37167 baseline rows,
126 model-ordered searches and 12851 spared decisions. Some folders hold
searches again: the three `_full` folders the 14 medium searches on boards
of 12 to 20, run to the end, and the two `_top` folders ending in `_full`
the high-effort replays. The audit shows that the numbers follow from the
logs. It cannot show that a prompt asked what was meant, and the Sudoku
fault above was found by reading the prompts.

## Schemas

`results/e5.csv` uses E1's twelve-column measurement schema unchanged, so the two
concatenate. Everything specific to the language model lives in sidecars.

```
e4.csv        instance,n,truth,repeat,model,temperature,claim,outcome,
              violation_kinds,n_violations,latency_s,prompt_tokens,
              completion_tokens,raw_path
e4_raw.jsonl  one record per call: prompt, raw reply, timestamps
e5.csv        instance,n,select,order,infer,seed,solved,backtracks,
              assignments,constraint_checks,values_pruned,seconds
e5_orderer.csv instance,condition,model,orderer_calls,orderer_seconds,
              cache_hits,cache_misses,repairs,failures
```

Every raw reply is kept. The report quotes at least one real failure verbatim,
and a quotation needs the original.

## Limitations

A language model API is not deterministic even at temperature zero, so repeated
runs will differ and the five E4 repetitions are too few to characterise that
spread. They detect gross instability, nothing finer.

E4 measures one prompt formulation. A different serialisation might do better or
worse, and this design cannot separate the model's capability from the prompt's
clarity. The report says so rather than generalising to the model as such.

E5 compares one base configuration on three small instances, chosen so that the
cost of calling the model stays affordable. Those instances are too easy to show
whether learned ordering would pay on instances where ordering actually matters.
Orderer latency is wall-clock and depends on network conditions on the day.

Neither experiment, as first run, found the size at which the model stops
working: E4 was wrong once in 210 calls and E5 never backtracked. Both were
therefore extended to larger instances. `docs/E6_MECHANISM.md` covers what the
model is doing when its ordering is right, and `docs/E7_SCALING.md` covers the
larger runs, the predictions recorded before them, and a follow-up that raises
the reasoning effort in the part of the tree where the wrong choices fall.

Both experiments depend on C's checker and A's solver at a fixed revision, which
the metadata records. Neither experiment validates the solver: E1 and the
known-answer tables do that, and E5 inherits their guarantee rather than
re-establishing it.
