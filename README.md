# CS5800 Constraint Satisfaction Project

One shared CSP model and solver support four complementary studies: heuristic
ablation, interactive visualization, independent verification, and language-model
experiments. The shared interface is version 1.0. Changes must remain compatible.

## Start here

Requires Python 3.11 or newer. The solver and tests use only the standard library.

```sh
python -m unittest discover -s tests -v
python -m csp.experiments.e1_ablation --timeout 10 --output results
```

For plots, install the optional dependencies first:

```sh
python -m pip install -r requirements.txt
```

```python
from csp.problems import nqueens
from csp.solver import backtrack, CONFIGS

result = backtrack(nqueens(8), count_all=True, **CONFIGS['C5'])
assert result.solution_count == 92
```

## Scope and ownership

| Member | Owns | Deliverables |
| --- | --- | --- |
| A | Shared core and E1 | Models, generators, six solver configurations, deterministic counters, ablation CSV and two plots, Handbook and quiz drafts |
| B | Interactive demonstration | Offline HTML/JavaScript visualizer, pruning and restoration animations, five-instance counter parity, backup recording |
| C | Independent verification and E3 | `csp/checker.py` without importing the solver, brute-force and external checks, three edge-case experiments |
| D | Language-model experiments E4/E5 | Direct-answer evaluation, safe value-ordering comparison, raw responses, call counts and timing |

E1 covers N-Queens (8, 12, 16, 20, 25, 30), three easy and three hard Sudoku
puzzles, Australia three-coloring, and contiguous US 48-state four-coloring:
14 instances × 6 configurations = 84 runs. Performance runs seek the first
solution; complete enumeration is reserved for correctness tests.

## Recorded results

The complete E1 matrix produced **77 solved trials and 7 timeouts** at a uniform
10-second limit. All returned solutions passed structural checks. See the
[measured summary](results/SUMMARY.md), [ablation figure](results/e1_ablation.png),
[N-Queens figure](results/e1_nqueens.png), and [three-minute talk](docs/TALK.md).
Timeouts are incomplete observations, not unsatisfiability proofs.

## Integration

- [API and counting contract](docs/API.md): exact ordering, counters, timeout semantics and callback signature.
- [Member integration guide](docs/INTEGRATION.md): separate entry points for B, C and D.
- [Independent checker and E3](docs/CHECKER.md): verification layers, known-answer table, edge-case protocol and results.
- [Requirements and adjustments](docs/REQUIREMENTS.md): scope, compatible additions and unresolved course details.
- [Dataset provenance](docs/DATA.md): fixed puzzle IDs and map conventions.
- [Experiment protocol](docs/EXPERIMENTS.md): reproducibility and interpretation.
- [Validation record](docs/VALIDATION.md) and [independent style review](docs/STYLE_REVIEW.md).
- [Handbook draft](docs/HANDBOOK.md), [two-page handout](docs/HANDBOOK.pdf),
  and [quiz draft](docs/KAHOOT.md).
- [Handbook review](docs/HANDBOOK_REVIEW.md): itemized checks and unavailable source requirements.

Use `member-a`, `member-b`, `member-c`, and `member-d` branches. A owns
`csp/csp.py` and `csp/solver.py`. Request at least one teammate review before
merging subsequent changes. The initial shared-core publication is a bootstrap;
no teammate review is implied.

C's independent checker, B's demonstration, D's experiments and personal course
submissions remain with their owners. No experimental outcome or review is
assumed on their behalf. Do not treat a timeout as proof of unsatisfiability.
