# Observed development defects

Only observed issues are recorded here. This is not a substitute for individual
course reflections or teammate verification.

| Date | Area | Observation | Detection | Correction |
| --- | --- | --- | --- | --- |
| 2026-11-26 | Sudoku test | A comprehension reused the result variable as an integer row index | First full test run raised AttributeError | Renamed row and column loop variables; reran uniqueness tests |

The initial red test runs also confirmed missing implementation modules before
production code was written; those expected TDD failures are not product defects.

## Independent review corrections

| Area | Observed problem | Test or reproduction | Correction |
| --- | --- | --- | --- |
| Callback exceptions | A provider TimeoutError was reported as a solver timeout | Callback deliberately raises TimeoutError | Separate private deadline exception; provider errors propagate |
| Callback output | None produced TypeError; overlong output was consumed unnecessarily | Non-iterable and overlong iterator regressions | ValueError for invalid permutations; read at most one extra candidate |
| Domain types | True was accepted as integer 1 in an AC-3 subset and result validation | Explicit boolean-value regressions | Reject booleans before equality-based membership checks |
| Deadline counters | A rejected assignment could finish after its deadline and count an unfinished node | Controlled-clock regression | Check the deadline before incrementing an exhausted-node counter |
| Provenance | Running outside the repository produced empty source hashes | Temporary-working-directory regression | Resolve source and Git paths from the loaded module |
| Experiment arguments | Invalid deadlines could truncate output before rejection | Negative and nonfinite deadline regressions | Validate before accessing output files |
| Process cleanup | Termination followed by an unbounded join could hang | Resistant-worker exercise and supervisor tests | Bounded joins with forced-kill escalation |

These are observed implementation defects and their actual corrections. They are
not reconstructed personal experiences or invented experimental outcomes.

## Plot verification

The first full rendering placed the missing C0 timeout mark on the left axis and
left insufficient room above maximum-value labels. A plot regression test first
reproduced the category-boundary problem. Explicit category limits and additional
vertical space corrected the figures; overlapping curves now use distinct
markers and line styles. The measured data were not changed.
