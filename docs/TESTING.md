# Test-first development and verification

## Development sequence

The core acceptance tests were written and executed before the core modules
existed. The first run failed with ModuleNotFoundError for `csp.csp`. The initial
implementation then passed the model, counting, restoration, callback and graph
checks. A test-variable naming defect in the Sudoku box check was corrected, and
all nine original core tests passed.

The experiment matrix and timeout-output tests were also written first. Their
initial run failed because `csp.experiments.e1_ablation` did not exist. After the
runner was implemented, all eleven tests passed locally and in the initial
GitHub workflow on Python 3.11 and 3.13.

The subsequent independent review added focused regression tests before fixing
callback exceptions, invalid domain values and experiment process handling.
The current suite includes an additional exhaustive-reference corpus: 100 finite
table-defined models compared with all six configurations, plus standalone AC-3
soundness checks. The corpus includes 50 satisfiable and 50 unsatisfiable models;
its recorded summary is in `results/architecture_validation.json`.

## Run the suite

```sh
python -m unittest discover -s tests -v
```

Tests cover known counts, Sudoku uniqueness and constraints, input restoration,
random-state isolation, callback snapshots and permutation validation, deadline
semantics, seeded graph generation, model validation and experiment output.
A test-first plotting regression checks that all configuration positions and
labels fit inside their panels. It is skipped when the optional plotting library
is absent; a separate continuous-integration job installs that library and runs
the test. The detailed current outcome is recorded in VALIDATION.md.

## What these checks do not establish

Passing A's tests does not mean B's JavaScript counters have been reconciled,
C's independent checker and external solver have been run, or D's experimental
responses have been validated. Those remain explicit integration gates.
The initial repository bootstrap is not a teammate-approved merge.
