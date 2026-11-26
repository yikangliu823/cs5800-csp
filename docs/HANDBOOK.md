<h1 align="center">Constraint Satisfaction with Backtracking (Draft)</h1>

<p align="center">Mengyuan Ding, Yanshi Liu, Yikang Liu, Bolin Zeng</p>

<p align="center">Northeastern University Oakland<br>5000 MacArthur Boulevard<br>Oakland, CA 94613, USA</p>

## I. Problem, Input, and Output

A constraint satisfaction problem (CSP) asks for values that satisfy all constraints
simultaneously [1]. The input consists of a set of variables $X$, a finite domain $D(x)$ for each
variable $x$, and constraints $C$ specifying compatible choices. The output is one complete legal assignment
or failure after exhaustive search. Enumeration instead counts every legal
assignment; a timeout means unfinished search, not proof of no solution.

In map coloring, variables are regions, domains are colors, and adjacent regions
must differ. In N-Queens, variables are columns and values are rows; two queens
must not share a row or diagonal. Scheduling similarly assigns time slots while
avoiding conflicts. Our solver handles binary constraints; Sudoku units are
represented by pairwise inequality constraints [2].

## II. Backtracking Search

Backtracking assigns one variable at a time and rejects values that conflict with
assigned neighbors. Optional constraint propagation removes impossible future
values. If a branch fails, its changes are restored before another value is tried.
Search starts with an empty assignment and the initial domains. With propagation
disabled, INFER returns true.

Algorithm 1. Backtracking search [3].

```text
Input:  Finite CSP (X, D, C); partial assignment A, initially empty.
Output: A complete legal assignment, or failure.
 1  SEARCH(A, D):
 2      if A assigns every variable: return a copy of A
 3      x = SELECT_UNASSIGNED_VARIABLE(A, D)
 4      for v in ORDER_VALUES(x, A, D):
 5          if x = v is consistent with A:
 6              save changes; set A[x] = v and D[x] = {v}
 7              if INFER(A, D) succeeds:
 8                  result = SEARCH(A, D)
 9                  if result is not failure: return result
10              restore domains; remove x from A
11      return failure
```

Enumeration records each solution and continues instead of returning early.
The implementation restores branch state even when search exits early.

## III. Worked Example and Propagation

Take the edge $A$-$B$, requiring different colors, with $D(A)=\{\mathrm{red},\mathrm{blue}\}$ and $D(B)=\{\mathrm{red}\}$.
Use static variable order $A$, $B$ and value order red, blue. Try $A=\mathrm{red}$: forward
checking deletes red from $B$, so $D(B)$ becomes empty and the branch fails. Undo $A=\mathrm{red}$
and restore both initial domains. Try $A=\mathrm{blue}$: $B$ keeps red. Assign $B=\mathrm{red}$ and return
the complete solution $\{A:\mathrm{blue},B:\mathrm{red}\}$. Restoring the domains permits the second
branch; a deletion from the first branch must not persist into it.

For stronger propagation, consider $A$-$B$-$C$ with every domain $\{\mathrm{red},\mathrm{blue}\}$. Assign
$A=\mathrm{red}$. Forward checking (FC) removes red from $B$ only. Maintaining arc consistency
(MAC) also propagates $D(B)=\{\mathrm{blue}\}$ to $C$, deleting blue and leaving $D(C)=\{\mathrm{red}\}$. Undoing
the choice restores both affected domains. These are illustrative traces, not
experimental timing measurements.

## IV. Ordering Heuristics and Inference

MRV means minimum remaining values; LCV means least constraining value. Variable
heuristics decide what to assign, value heuristics decide what to try first, and
inference deletes impossible choices without selecting a solution.

Table I. Variable ordering, value ordering, and inference.

| Technique | Decision or effect | Main tradeoff |
| --- | --- | --- |
| MRV | Select the variable with the fewest currently legal values | Extra checks can expose failure earlier |
| Degree | Break MRV ties using the most unassigned neighbors | Prioritize constraints on more neighbors |
| LCV | Try values eliminating the fewest neighbor values | Extra checks preserve future options |
| FC | Prune incompatible values from unassigned neighbors | Detect local domain wipeout |
| MAC | Use AC-3 to propagate deletions through the graph | Stronger pruning costs more per node |

An arc $x \to y$ is consistent when each value of $x$ has a compatible supporting
value in $y$. AC-3 revises directed arcs and requeues affected incoming arcs after
a deletion. MAC applies this during search. None of these heuristics guarantees
fewer checks or faster execution on every instance.

## V. Correctness and Limitations

Soundness follows because each accepted assignment satisfies constraints with
assigned neighbors, and every binary constraint has been checked at a complete
assignment. FC and AC-3
remove only values that cannot extend the current branch to a solution.
Completeness follows from finite domains, exhaustive candidate exploration, sound
pruning and exact restoration, which ensure that no legal solution is skipped. A callback may reorder
candidates but must not omit them.

Arc consistency is not satisfiability. A triangle with two colors has support
across each edge, so initial AC-3 deletes nothing. Yet choosing either color at
one vertex forces both other vertices to the same color, violating their shared
edge. Search is still needed to establish the contradiction.

## VI. Complexity and Verification

For $n$ variables with at most $d$ values each, the search tree has exponentially many
nodes in the worst case ($O(d^n)$ for $d \ge 2$). Checking and inference add costs at each
node. Standard AC-3 costs $O(ed^3)$ in the worst case for $e$ directed arcs; MAC may
pay this repeatedly. Space beyond the stored model is $O(nd+e)$ for domains,
restoration records, the active arc queue and recursion, with no list of all
solutions retained. Heuristics do not remove the general exponential worst case.

Evaluation should record attempted assignments, consistency-routine calls,
propagation deletions, and exhausted search nodes with no solution below them.
Execution time is a supplementary measure.
Known checks are 8-Queens: 92 solutions; Australia: 18 labeled colorings;
two-color triangle and three-color K4: zero. An independent verifier should
check complete assignments without reusing search logic.

## References

[1] P. Norvig. *csp.py*. Accessed: Nov. 26, 2026. [Online]. Available: [https://aima.cs.berkeley.edu/python/csp.html](https://aima.cs.berkeley.edu/python/csp.html)

[2] P. Norvig. "Solving Every Sudoku Puzzle." 2006. Accessed: Nov. 26, 2026. [Online]. Available: [https://norvig.com/sudoku.html](https://norvig.com/sudoku.html)

[3] CS5800 Project Team. *CS5800 CSP Solver*. (ver. 1.0.0, 2026). GitHub, private repository. Accessed: Nov. 26, 2026. [Online]. Available: [https://github.com/yikangliu823/cs5800-csp/blob/v1.0.0/csp/solver.py](https://github.com/yikangliu823/cs5800-csp/blob/v1.0.0/csp/solver.py)
