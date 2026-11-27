# Independent verification and E3

Member C's block: `csp/checker.py`, the known-answer table and the three E3
edge cases. No shared-core file was changed. Three existing files were
touched: the workflow gains one job, and `README.md` and `docs/VALIDATION.md`
gain a pointer to this document. A new `.gitattributes` keeps CSV files on LF
line endings.

| File | Purpose |
| --- | --- |
| `csp/checker.py` | Three verification layers; never imports the solver |
| `csp/experiments/known_answers.py` | Known-answer table and re-verification of saved solutions |
| `csp/experiments/e3_edges.py` | E3 runs, independent judgment, summary and figures |
| `tests/test_checker.py`, `test_known_answers.py`, `test_e3.py`, `test_mutants.py` | 92 tests |
| `requirements-verify.txt` | Optional external solvers for layer 3 |
| `.github/workflows/tests.yml` | One added job, `verify`, that installs them |

## Use the checker

```python
from csp import checker
from csp.experiments import known_answers

model = known_answers.model("australia")      # or problems.australia()
answer = {"WA": 0, "NT": 0, "SA": 2, "Q": 0, "NSW": 1, "V": 0, "T": 0}
checker.verify(model, answer)                 # False
for problem in checker.violations(model, answer):
    print(problem.kind, "|", problem)
# constraint | WA=0 and NT=0 violate their constraint
# constraint | NT=0 and Q=0 violate their constraint
```

`verify` returns a boolean and never raises on a malformed answer.
`violations` returns every reason, in a fixed order, as `Violation(kind,
variables, values)`; `str()` gives one readable line. The kinds are:

| Kind | Meaning |
| --- | --- |
| `format` | The answer is not a mapping, for example `None` or a list |
| `missing` | A variable has no value |
| `unknown` | A key is not a variable of the instance |
| `domain` | The value is not in the variable's initial domain |
| `constraint` | Two neighbors violate the model's predicate; both are named |

Facts that D's experiments depend on:

- Keys must be exactly `model.variables`: `WA NT Q SA NSW V T` for Australia,
  `Q0`..`Q{n-1}` for N-Queens (one variable per column; the value is the
  row), `r{row}c{col}` with zero-based row and column for Sudoku, and
  `A B C` (and `D`) for the triangle and K4.
- Values are compared by exact type. `True`, `1.0` and `"1"` are not `1`.
  Colors are `0, 1, 2`, queen rows are `0..n-1`, Sudoku digits are `1..9`
  on a 9-by-9 grid and `1..4` on the 4-by-4 fixture.
- A `missing` or `unknown` violation means the keys do not match. Treat it as
  a naming or parsing problem before counting a broken constraint.
- Sudoku givens are singleton domains, so overwriting a clue is a `domain`
  violation.
- The 4-by-4 fixture `sudoku4()` has **two** solutions. Grade a 4-by-4 answer
  with `verify`, never by comparing it with one reference grid.
- Triangle and K4 have zero solutions (exhaustive: 0 of 8 and 0 of 81
  assignments). Any assignment an LLM offers for them fails `verify`; a "no
  solution" reply must be recognized by D before calling the checker.
- For E5, call `checker.verify(model, result.solution)` when `result.solved`
  is true; an unsolved result has no solution to check.
- `known_answers.model(name)` builds an instance from its result-file name:
  `australia`, `australia2`, `usa48`, `triangle2`, `k4`, `sudoku4`,
  `nqueens_N`, `nqueens_8_low`, `sudoku_easy_1..3`, `sudoku_hard_1..3`.

## Three layers

| Layer | Functions | Depends on | Limit |
| --- | --- | --- | --- |
| 1 | `verify`, `violations` | The model's data and predicate | One assignment at a time |
| 2 | `brute_force_count`, `brute_force_solutions` | The same, over the whole Cartesian product | 20,000,000 assignments (8-Queens has 16,777,216) |
| 3 | `external_solve`, `external_count`, `external_solutions` | OR-Tools CP-SAT [1] or python-constraint [2] | Needs `requirements-verify.txt` |

Two further functions judge propagation. `arc_consistent(model, domains)`
tests the definition of arc consistency [3] directly: every value has a
compatible partner across each of its edges. `arc_closure(model)` deletes
unsupported values until nothing changes, with no queue. E3 uses both to
confirm what `solver.ac3` returns.

Independence is a property of the source, and it is tested. The checker
imports only the standard library at module level, never imports
`csp.solver`, and never calls `CSP.consistent`. One test loads `checker.py`
in a process where importing the `csp` package raises, and it still works;
another spies on the solver's entry points and on `CSP.consistent` and finds
no call from any layer. Importing `csp.checker` normally does load the
solver, because `csp/__init__.py` imports it; the checker does not use it.

Layer 2 has no search order and no pruning: each edge is tabulated by
calling the predicate on every value pair, and every complete assignment is
tested against every table. Layer 3 encodes the same instance twice: CP-SAT
receives tables of value pairs, python-constraint receives a callback per
edge. The checker also judges what the external solvers return.

What the layers share, and what the checker cannot see: all three layers use
the same edge list and the same wrapper around the model's predicate, and
they trust the predicate and the instance generators. A mistake there would
make the layers agree on a wrong answer. It is exposed only by the
known-answer rows, whose expected values come from outside the project.

## Known-answer table

```sh
python -m pip install -r requirements-verify.txt
python -m csp.experiments.known_answers        # all 18 rows, about 2 minutes
```

The command writes `results/known_answers.csv` (one line per check) and
`results/known_answers.md`, and exits with an error if any check disagrees.
It refuses to run without an external solver unless `--no-external` is
given. A reduced run writes the same two file names, so send it elsewhere to
keep the recorded table; the file header states which rows were evaluated:

```sh
python -m csp.experiments.known_answers --required --output /tmp/known
```

Each row is checked by:

- the solver in every configuration that can finish, in two modes:
  enumerating all solutions (`count_all=True`, `complete=True`, the count
  must match) and stopping at the first solution (the checker must accept
  it); both must report the matching `solved` and `status` fields;
- exhaustive enumeration, when the instance has at most 20,000,000
  assignments;
- each installed external solver, asked for one solution more than expected;
- the published solution, where one exists.

`usa48` is only known to be satisfiable, so it has no count and is run to
the first solution only.

| Instance | Expected | Source | A mismatch exposes |
| --- | ---: | --- | --- |
| `nqueens_8` | 92 | OEIS A000170 [4] | Pruned values that are not restored |
| `australia` | 18 | 3! mainland colorings times 3 for Tasmania | The same, derivable by hand |
| `triangle2` | 0 | An odd cycle has no 2-coloring | A wrong unsatisfiable verdict |
| `k4` | 0 | Four mutually adjacent vertices need four colors | A wrong unsatisfiable verdict |
| `sudoku_easy_1` | 1, the published grid | Norvig's essay [5] | A wrong model or a missed second solution |

Thirteen further rows cover 4- to 7-Queens, 8-Queens with the first queen
restricted to rows 0 to 2, two-color Australia, `sudoku4`, `usa48` and the
other five Sudoku puzzles. The three hard puzzles have published solutions
[6]; `sudoku_easy_2` and `sudoku_easy_3` do not, so their rows show
agreement between the solver and two external solvers. Sudoku rows use C1 to
C5 because C0 cannot finish a 9-by-9 puzzle (see E1).

Recorded run: all 308 checks agree, with both external solvers. The same
command re-verifies the solutions stored in `results/e1_solutions.jsonl`
with the independent checker; it looks for that file beside the output and
then in the project's `results` directory. In the recorded run all 77 stored
solutions are accepted, and 7 records hold no solution because those trials
timed out. A file with nothing to verify fails the run.

## What the table can and cannot catch

`tests/test_mutants.py` seeds one defect at a time into an in-memory copy of
`csp/solver.py` and runs the table against it.

| Seeded defect | Answers change? | Seen by |
| --- | --- | --- |
| Pruned values not restored on backtrack | Yes, with FC or MAC only | 8-Queens counts 0 instead of 92 under C3 to C5; C0 to C2 still count 92 |
| Variables share one domain set | Yes, with FC or MAC only | The same rows |
| Assigned variable keeps its singleton domain | Yes, in every configuration | 92 and 18 rows |
| Consistency guard ignored | Yes, without inference | Triangle and K4 return assignments that `verify` rejects |
| `solved` or `status` set wrongly | The verdict fields only | Triangle and K4 rows, which compare both fields |
| Root skips one value and repeats another | Yes, but 8-Queens still counts 92 | `nqueens_8_low` counts 16 instead of 28 |
| MRV uses the original domain size | No | Counters only: on 8-Queens MRV equals static (105 backtracks, not 67) |
| AC-3 does not requeue arcs | No | `arc_consistent` rejects the output of standalone `ac3` on a chain; inside search, counters only (MAC needs 12 backtracks on 8-Queens, not 2) |

Three consequences. All six configurations must be run, because the first
two defects are invisible under C0 to C2 and the fourth under C3 to C5. A
count on a symmetric instance can hide a search that visits the wrong part
of the tree, which is why one row breaks the symmetry. And a verifier of
answers cannot detect a defect that changes only the cost of the search;
those need the counter comparison with B's port. In particular the weakened
MAC still backtracks less than FC, so "MAC no better than FC" is not a
usable symptom of the requeue defect.

## E3 protocol

```sh
python -m csp.experiments.e3_edges --output results
```

78 solver runs and 4 standalone AC-3 runs, seed 0, all deterministic. Each
solver result is compared with exhaustive enumeration of the same instance.
Each AC-3 result is compared with the checker's own fixpoint: the remaining
domains must equal it, the reported deletions must equal the values actually
missing, and no value used by a solution may be gone. The main CSV
`results/e3_edges.csv` has exactly the shared twelve columns. The sidecar
`e3_status.csv` adds the case, `count_all`, status, completeness, solution
count, the exhaustive reference count and the checker's verdict, joined by
instance, select, order, infer and seed. `e3_ac3.csv` holds propagation
without search. `e3_summary.md` is generated from these files. The command
fails if the checker does not confirm every result; `--plot-only` rebuilds
the summary and figures from the saved records and fails in the same way.

Instance names: `triangle2` and `k4` match `results/parity.json`, and their
counters equal those fixtures. `australia_T_first` and `australia_T_last`
stop at the first solution, `australia_all_T_*` enumerate all 18 solutions,
and `australia2_T_*` use two colors. Tasmania is moved by reordering the
variables of a fresh model; `problems.py` is untouched.

## E3 measured results

**Triangle, two colors.** AC-3 alone deletes 0 of 6 values (18 checks) and
reports the instance arc consistent, yet it has no solution. Static search
(C0) needs 10 assignments and 5 backtracks to prove that. With MAC inside
search (C4) the proof takes 2 assignments and 1 backtrack: propagation
shortens the search but does not replace it. K4 and two-color Australia are
also arc consistent and unsatisfiable.

**K4, three colors.** Within one inference level, the six variable and value
orderings search identically: 16 backtracks and 48 assignments without
inference, 10 and 15 with FC, 4 and 9 with MAC. Ordering changes only the
constraint checks: 48 to 276 without inference, 72 to 171 with FC, 231 to
312 with MAC. No configuration avoids search. The 48 assignments are
3 + 9 + 18 + 18 by level.

**Tasmania first or last.** With three colors and first-solution search the
position of Tasmania changes neither backtracks nor assignments in any
configuration (static search: 0 backtracks and 11 assignments both ways).
Only MAC with static or MRV selection pays for it, in constraint checks:
54 more (265 against 211, and 327 against 273), because the propagation pass
after assigning Tasmania first runs on unreduced mainland domains. The
search itself grows only when the subtree below Tasmania must be exhausted.
With two colors the mainland has no coloring, and static search needs 15
backtracks and 30 assignments with Tasmania first against 7 and 14 with it
last: the mainland proof is repeated for each color of Tasmania. Enumerating
all 18 three-color solutions takes 309 against 120 assignments. FC and MAC
shrink the mainland proof but keep the repetition (7 against 3, and 3
against 1 backtracks), because no arc links Tasmania to the mainland. The
degree tie-break removes it: `mrv+degree` gives equal counters for both
declarations.

Three points differ from what the task sheet expected and should be worded
accordingly in slides and reports:

1. K4 does not "traverse the whole tree": 48 of the 120 nodes of the raw
   tree are attempted, because inconsistent values are rejected.
2. "Heuristics cannot help" holds for ordering (MRV, degree, LCV) but not
   for inference, which reduces backtracks from 16 to 10 to 4.
3. Tasmania-first leaves backtracks and assignments unchanged in
   first-solution mode on the standard map; the two-color and enumeration
   variants were added to show the effect.

## References

[1] L. Perron and F. Didier. *CP-SAT*. (ver. 9.15, 2026). Google. Accessed: Nov. 26, 2026. [Online]. Available: https://developers.google.com/optimization/cp/cp_solver/

[2] G. Niemeyer. *python-constraint*. (ver. 1.4.0, 2018). Accessed: Nov. 26, 2026. [Online]. Available: https://pypi.org/project/python-constraint/

[3] A. K. Mackworth, "Consistency in networks of relations," *Artif. Intell.*, vol. 8, no. 1, pp. 99-118, Feb. 1977, doi: 10.1016/0004-3702(77)90007-8.

[4] OEIS Foundation Inc. "A000170: Number of ways of placing n nonattacking queens on an n X n board." Accessed: Nov. 26, 2026. [Online]. Available: https://oeis.org/A000170

[5] P. Norvig. "Solving Every Sudoku Puzzle." Accessed: Nov. 26, 2026. [Online]. Available: https://norvig.com/sudoku.html

[6] P. Norvig. Solutions of the 95 hard puzzles. Accessed: Nov. 26, 2026. [Online]. Available: https://norvig.com/top95solutions.html
