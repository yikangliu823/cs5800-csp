# Architecture and design rationale

## Small public surface

`csp.py` owns the problem representation, `problems.py` constructs data, and
`solver.py` owns search and propagation. Experiments consume these public modules;
the core has no plotting, network or optional-library dependency. The independent
checker belongs to C and is deliberately not part of the solver implementation.

Binary constraints are sufficient for every required family. Sudoku all-different
units become pairwise inequality edges. This keeps FC, AC-3 and the browser port
on the same model. Constraints are pure predicates; the neighbor graph is
symmetric and its declared iteration order is stable.

## Search state belongs to each call

Each solve copies initial domains and creates its own assignment and random
generator. A branch records propagation deletions, restricts the chosen variable
to its value, and restores changes in a finally block. This prevents a failed
branch, timeout or callback exception from corrupting the caller's model. Reusing
an instance in multiple experiments does not inherit the last run's pruning.

The solver stores the first solution and an integer count, not the full solution
set. This supports known-count verification without memory proportional to the
number of solutions. Enumeration and first-solution performance runs are explicit,
different requests.

## Correctness before propagation optimization

MRV computes current legal choices even without inference. MAC starts a complete
ordered arc queue after each assignment, which handles singleton givens without
assuming an earlier propagation pass. A more optimized queue policy could be
faster but would change the operational counters and browser-port contract.
Version 1.0 prioritizes a straightforward reference implementation. Any future
optimization must be versioned, tested and coordinated with B.

## Extension points preserve completeness

A value-ordering callback receives immutable snapshots and must return an exact
permutation. It can change exploration order, not remove legal search branches.
The callback is ordinary trusted Python, so it is not isolated from external
state. D must enforce network deadlines and retain raw response records.

Independent AC-3 returns copied domains and its own counters. C can demonstrate
that local arc consistency does not imply satisfiability without triggering a
search or mutating the original instance.

## Evidence is separate from presentation

The experiment runner writes the fixed shared CSV, a status sidecar, solution
records and a source-hash manifest. Plotting reads those saved observations and
omits incomplete runs from completed-cost comparisons. A process watchdog bounds
an unresponsive worker. Neither a timeout nor a worker error is a negative proof.

B's parity fixtures establish a reproducible target, not proof that B's port
already matches it. A's structural result validation is useful but does not
replace C's independently implemented checker or external solver comparison.
