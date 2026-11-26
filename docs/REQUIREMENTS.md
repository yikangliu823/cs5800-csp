# Requirements and compatible adjustments

The uploaded four-member task sheet is the primary project specification. Course
Handbook and quiz requirements were recovered from the referenced conversation;
the original course documents were not attached to this workspace. Check final
submission wording, deadlines and presentation length against those originals.

| Requirement | Implementation or ownership |
| --- | --- |
| Frozen model and solver signatures | Preserved; optional keyword-only extensions documented in API.md |
| Six incremental configurations | C0 through C5 |
| All required problem generators | Australia, N-Queens, Sudoku, random graphs, triangle, K4; plus USA48 and Sudoku4 |
| Exact solution-count acceptance | Enumeration tests for 92, 18, 0, 0; six fixed Sudoku uniqueness checks |
| E1 four families, 84 combinations | Reproducible runner with per-run timeout and two plots |
| Shared twelve-column CSV | Unchanged, with status in a separate joined CSV |
| Handbook and two quiz questions | English drafts; final group approval and submission still required |
| Independent checker and cross-language parity | Handoff artifacts supplied; C and B retain responsibility |

## Clarifications

`solution_count` fixes the missing enumeration output. `complete` and `status`
prevent timeout results being mistaken for proofs. An independent AC-3 API enables
C's propagation experiment. Safe callbacks and seeded random order enable D's
comparison without changing the required default behavior.

The task sheet's strict claim that MRV must always beat static is not a valid
correctness criterion. Test current legal-domain selection and report measured
results, including ties or regressions. Similarly, cumulative ablation estimates
conditional increments, not independent causal contributions of every heuristic.

The requested domain-wipeout animation needs propagation enabled and an explicit
manual Q=2 branch after WA=0 and NT=1; see INTEGRATION.md. The default FC path
does not produce this wipeout. With inference disabled, show failed value checks
instead. These are
explicit specification adjustments for group review, not silent scope changes.

A defect record must describe an observed issue and its actual fix. Do not invent
entries to satisfy a quota. The group still owns its required process reflections
and personal submissions. No teammate review or external verification is implied
by the initial code publication.
