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

`invalid_solution` rows also carry the violation kinds `checker.violations`
returned, drawn from `format`, `missing`, `unknown`, `domain` and `constraint`.
These are C's names, not new ones, so E4 and the known-answer tables agree.

`false_sat` is the headline number. It is the case where the model produced
confident, well-formed, entirely wrong output, and no amount of reading the
answer would reveal it: only the verifier does.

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
cannot interrupt a blocked callback. On client timeout or transport error the
callback falls back to canonical order and increments `failures`.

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

## Run

```sh
export CSP_LLM_API_KEY=...
python -m csp.experiments.e4_llm_direct --model <id> --repeats 5 --output results
python -m csp.experiments.e5_llm_order  --model <id> --output results
```

Both accept `--dry-run`, which exercises the full pipeline against a stub client
that returns canonical order and a fixed assignment. The dry run makes no network
call and must pass before any paid run.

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

Both experiments depend on C's checker and A's solver at a fixed revision, which
the metadata records. Neither experiment validates the solver: E1 and the
known-answer tables do that, and E5 inherits their guarantee rather than
re-establishing it.
