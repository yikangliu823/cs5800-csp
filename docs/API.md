# Shared API version 1.0

## Model

`CSP(variables, domains, neighbors, constraint=different, metadata={})` preserves
the required first three constructor arguments. Variables are unique strings;
domains contain integers or strings, excluding booleans. Neighbor edges must be
symmetric, with no self edges. The binary predicate must be pure and satisfy
`constraint(x,a,y,b) == constraint(y,b,x,a)`. Unary constraints belong in initial
domains. Higher-order constraints must first be modeled as binary constraints.

`consistent(var, val, assignment)` checks only assigned neighbors, in declared
variable order, stopping at the first violated binary constraint. It does not
validate domain membership or assignment completeness. A model is read-only for
the duration of a solve. Each call copies domains and leaves the input unchanged.

## Solver

```python
backtrack(csp, *, select='static', order='static', infer='none',
          count_all=False, seed=0, value_orderer=None, timeout=None) -> Stats
```

| ID | select | order | infer |
| --- | --- | --- | --- |
| C0 | static | static | none |
| C1 | mrv | static | none |
| C2 | mrv+degree | static | none |
| C3 | mrv+degree | static | fc |
| C4 | mrv+degree | static | mac |
| C5 | mrv+degree | lcv | mac |

`Stats` keeps the required `solved`, `solution`, `backtracks`, `assignments`,
`constraint_checks`, `values_pruned`, `seconds`. Compatible additions:
`solution_count`, `status`, `complete`, `orderer_calls`, `orderer_seconds`.

`solution` is the first full assignment, or None. `solution_count` counts solutions
actually found, with no symmetry reduction. `complete` means the requested search
finished: first-solution mode need not enumerate all solutions. With
`count_all=True`, only `complete=True` establishes the exact count. On timeout,
counts are partial lower bounds; a solution already found is retained.
`status` is `solved`, `unsatisfiable`, or `timeout`. `solved=False` alone never
proves unsatisfiability. An empty CSP has one solution, the empty assignment.

## Deterministic algorithm contract

1. Variables and all neighbor loops use `csp.variables` order, never set order.
   Values are integers ascending, then strings in Unicode code-point order.
2. Static selection takes the first unassigned variable. MRV explicitly tests
   every current value against the partial assignment, including with inference.
   Degree breaks MRV ties by number of unassigned neighbors descending; remaining
   ties use declared variable order. MRV does not prefilter the selected domain.
3. Static values use canonical order. LCV counts incompatible values of unassigned
   neighbors in their current domains; ties use canonical value order.
4. Each consistent assignment temporarily restricts its own domain to a singleton.
   This restriction is not propagation pruning. FC visits unassigned neighbors,
   tests every current value, and stops after the first empty neighbor domain.
5. MAC uses AC-3 with a full queue after every consistent assignment, with no
   initial preprocessing. This handles unpropagated Sudoku givens consistently.
   Initial arcs are `(x,y)` in variable/neighbor order. The queue is FIFO and has
   no duplicate pending arcs. Revise tests x values and y supports in canonical
   order and stops at the first support. On change, append `(z,x)` for every
   neighbor z except y, unless already pending. Stop on domain wipeout.
6. Every recursive branch restores all domain changes in reverse deletion order,
   then restores the assigned variable's prior domain and removes its assignment.
   Enumeration keeps searching after successes. No memoization or symmetry
   breaking is applied.

## Four counters

| Counter | Exact increment |
| --- | --- |
| assignments | Each candidate attempted by the search loop, even if inconsistent |
| constraint_checks | Each solver call to `consistent`, including MRV, LCV, FC and each AC-3 support pair; a multi-neighbor call counts once |
| values_pruned | Each actual FC/AC-3 deletion, including repeated deletions on different branches; excluding singleton restriction and restoration |
| backtracks | Each exhausted recursive variable node whose entire subtree contains zero solutions |

An inference failure itself adds no extra backtrack node. A successful enumeration
subtree adds no backtrack when exhausted. A timed-out unfinished node adds none.
External result validation is outside solver counters. Timing is nondeterministic.

## Independent propagation

`ac3(csp, *, domains=None) -> AC3Result` copies the supplied domains (or the initial
ones) and returns `consistent`, `domains`, `constraint_checks`, `values_pruned`.
Supplied domains must cover exactly the variables and be subsets of initial
domains. `consistent=True` means no domain wipeout, not that a solution exists.
Triangle two-coloring is arc-consistent but unsatisfiable.

## D's value ordering

`order='random'` uses an isolated `random.Random(seed)` and never changes global
random state. Cross-language parity fixtures use static/LCV only: another runtime
must reproduce Python's generator and shuffle to match random ordering.

A custom callback uses `order='static'` and:

```python
def value_orderer(var, assignment, domains, candidates):
    return tuple(reversed(candidates))
```

`assignment` and `domains` are read-only snapshot mappings; domain values are
frozensets; candidates is a canonical tuple. Return every candidate exactly once,
with no additions, omissions or duplicates. Invalid output raises ValueError;
callback exceptions propagate. No silent fallback or result fabrication occurs.
The callback cannot mutate search state through its arguments. It is trusted
Python code, not an isolation boundary. Calls and elapsed callback time are
recorded. Network deadlines must be set inside D's client: solver timeouts are
cooperative and cannot interrupt a blocked callback. The E1 process watchdog
provides a separate hard outer limit.
