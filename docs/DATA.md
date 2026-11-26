# Dataset provenance

- Sudoku: first three records from Peter Norvig's
  [easy50](https://norvig.com/easy50.txt) and
  [top95](https://norvig.com/top95.txt), retrieved November 26, 2026.
  Local `csp/data/sudoku.json` freezes these six puzzles. The labels easy and hard
  are dataset labels, not a claim that every algorithm experiences that ordering.
  The source explanation is [Solving Every Sudoku Puzzle](https://norvig.com/sudoku.html).
- Australia: seven-region textbook graph, nine edges, three labeled colors.
  Tasmania is disconnected. Six mainland colorings times three Tasmania choices
  yield 18 solutions. No color-permutation quotient is taken.
- USA: 48 contiguous states, four labeled colors, state abbreviations sorted
  alphabetically. Land and shared-river borders are edges; open-water-only
  boundaries and point-only Four Corners contacts are excluded. Alaska, Hawaii and the District of Columbia are excluded.
  The [textbook map example](https://aima.cs.berkeley.edu/python/csp.html) was consulted,
  but its old list contains errors (including NY-CA and KA for KS) and was not
  copied directly. The model explicitly includes NY-CT, IL-KY and IN-OH.
- N-Queens: one variable per column, rows 0 through n-1, row and diagonal binary
  constraints. Count all placements without symmetry reduction.
- Random graphs: exactly m distinct undirected edges, sampled from lexicographic
  variable-pair enumeration with a local seeded Python random generator.
- The 4x4 Sudoku fixture is a project fixture for integration, not part of E1.

All benchmarks load local data; internet access is unnecessary at runtime.
