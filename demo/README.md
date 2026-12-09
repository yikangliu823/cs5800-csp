# B: interactive propagation visualizer

`index.html` is the deliverable: one offline file, double-click to open. No Python, no network.

## What it shows

- Each variable carries one chip per value in its domain.
- Forward checking / AC-3 turns a chip **gray** (crossed, with the name of the assignment that removed it). It is not deleted.
- An emptied domain **flashes red** before anything is undone.
- Backtracking puts gray chips back **one by one**, in reverse deletion order. The undo stack shows which assignment removed what; the entry being undone is popped.
- Clicking a chip tells when it was removed, by whom, and when it comes back.
- Four counters use the shared definitions in `docs/API.md`; for the five reference instances and C0–C5 the final counters are compared live with the Python results.

Guided scenes (buttons, or `index.html#scene=<id>`):

| id | scene |
| --- | --- |
| `fc-early` | Australia, FC, manual branch Q = blue first: SA wipeout, restore, continue (INTEGRATION.md) |
| `no-fc-late` | Same choices without FC: the dead end is found only when SA is reached |
| `triangle` | AC-3 alone removes 0 values, yet the 2-color triangle is unsolvable (MAC proves it) |
| `mrv-degree` | Australia with MRV + degree: before each choice every unassigned region shows "values left · unassigned neighbors"; the winner is highlighted and the tie-break is explained |
| `lcv-queens` | 8 queens with LCV: each candidate row shows how many squares it would take from the other columns; the smallest is tried first (on Australia every color ties, so LCV is shown here) |
| `queens-fc` | 8 queens with FC on the board view |

With MRV or LCV on, the choice itself is a step. Its caption also says how many constraint checks the counting cost, which is why MRV raises the check counter.

Free exploration: any of the five reference problems or N-Queens (n = 4–12), any of C0–C5 or a custom select/order/infer combination.

## Files

| file | role |
| --- | --- |
| `solver.mjs` | Line-by-line port of `csp/solver.py` (API 1.0). Optional event trace; tracing never calls the counted check |
| `trace.mjs` | Solver events → visual steps with state snapshots → timeline |
| `fig.js` | Drawing: constraint graph or N-Queens board, domain chips, undo stack. The picture is a pure function of time |
| `player.js` | Controls, inputs, scenes, captions, counters, parity badge |
| `page.html` | Page template and styles |
| `build.mjs` | Inlines everything into `index.html` |
| `parity.test.mjs` | Counter parity against `results/parity.json`, known solution counts, triangle AC-3 |

The timeline queries (`段序`, `呈现`, `已播事件数`) are copied verbatim at build time from Analogy-Engine's `present/shell/timeline-rt.mjs` (set `AE_HOME`). The built `index.html` has no dependency.

## Verify

```sh
node demo/parity.test.mjs          # 30 rows (5 instances × C0–C5) must be equal; 92 / 18 / 0 / 0 solutions
node demo/parity.test.mjs --write  # also writes results/b_parity.csv in the shared 12-column format
node demo/build.mjs                # rebuild index.html
node demo/export_solutions.mjs     # every JS solution → results/b_solutions.json
python3 demo/verify_with_checker.py  # C's independent checker: all solutions valid, counts = brute force
AE_HOME=<Analogy-Engine> node demo/browser-parity.mjs  # the same 30 runs inside the built page
```

C's checker (`csp/checker.py`, which never imports the solver) verified, on 2026-12-08: 30 first solutions, 732 enumerated solutions (18 / 92 / 0 / 0 / 12 per configuration, equal to brute force; 8-queens against the known 92) and the solution of every guided scene, including the manual branch. A corrupted solution and a duplicated one were both reported.

Results recorded on 2026-12-04: all 30 rows equal on backtracks, assignments, constraint checks, values pruned, solution and status; count_all gives 92, 18, 0, 0 under every configuration.
Seven deliberately injected bugs were all detected (no domain restore, MRV on initial domains, AC-3 without re-queue, FC without early stop, degree tie flipped, LCV reversed, shared domain set). Two of them (FC early stop, LCV reversed) differ from the reference on only one row each, so the fixture set is thin there.

The manual-branch scene changes the value order on purpose; its counters are not compared with the reference.
