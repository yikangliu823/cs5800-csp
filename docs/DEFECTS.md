# Observed development defects

Only observed issues are recorded here. This is not a substitute for individual
course reflections or teammate verification.

| Date | Area | Observation | Detection | Correction |
| --- | --- | --- | --- | --- |
| 2026-11-26 | Sudoku test | A comprehension reused the result variable as an integer row index | First full test run raised AttributeError | Renamed row and column loop variables; reran uniqueness tests |

The initial red test runs also confirmed missing implementation modules before
production code was written; those expected TDD failures are not product defects.
