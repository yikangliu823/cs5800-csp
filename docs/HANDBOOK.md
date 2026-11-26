<h1 align="center">Shared Handbook Draft</h1>

<p align="center">Mengyuan Ding, Yanshi Liu, Yikang Liu, Bolin Zeng</p>

## 1. Problem, input and output

A constraint satisfaction problem (CSP) asks for values that satisfy all constraints
simultaneously [1]. Input: variables X, a finite domain D(X) for each variable, and
constraints C specifying compatible choices. Output: one complete legal assignment,
or failure after exhaustive search. Enumeration instead counts every legal
assignment; a timeout means unfinished search, not proof of no solution.

In map coloring, variables are regions, domains are colors, and adjacent regions
must differ. In N-Queens, variables are columns and values are rows; two queens
must not share a row or diagonal. Scheduling similarly assigns time slots while
avoiding conflicts. Our solver handles binary constraints; Sudoku units are
represented by pairwise inequality constraints [2].

## 2. Core idea and pseudocode

Assign one variable at a time. Reject values conflicting with assigned neighbors.
Optionally propagate constraints to remove impossible future values. If the branch
fails, restore its changes before trying another value. Start with an empty
assignment and the initial domains. With propagation disabled, INFER returns true.

Algorithm 1. Backtracking search (project pseudocode [3]).

```text
Input:  Finite CSP (X, D, C); partial assignment A, initially empty.
Output: A complete legal assignment, or failure.
 1  SEARCH(A, D):
 2      if A assigns every variable: return a copy of A
 3      X = SELECT_UNASSIGNED_VARIABLE(A, D)
 4      for v in ORDER_VALUES(X, A, D):
 5          if X = v is consistent with A:
 6              save changes; set A[X] = v and D[X] = {v}
 7              if INFER(A, D) succeeds:
 8                  result = SEARCH(A, D)
 9                  if result is not failure: return result
10              restore domains; remove X from A
11      return failure
```

Enumeration records each solution and continues instead of returning early.
The implementation restores branch state even when search exits early.

## 3. Worked example and propagation

Take the edge A-B, requiring different colors, with D(A)={red, blue} and D(B)={red}.
Use static variable order A, B and value order red, blue. Try A=red: forward
checking deletes red from B, so B becomes empty and the branch fails. Undo A=red
and restore both initial domains. Try A=blue: B keeps red. Assign B=red and return
the complete solution {A: blue, B: red}. Restoration is what makes the second
branch possible; a deletion from the first branch must not persist into it.

For stronger propagation, consider A-B-C with every domain {red, blue}. Assign
A=red. Forward checking (FC) removes red from B only. Maintaining arc consistency
(MAC) also propagates B={blue} to C, deleting blue and leaving C={red}. Undoing
the choice restores both affected domains. These are illustrative traces, not
experimental timing measurements.

## 4. Choosing variables, values and inference

MRV means minimum remaining values; LCV means least constraining value. Variable
heuristics decide what to assign, value heuristics decide what to try first, and
inference deletes impossible choices without selecting a solution for us.

| Technique | Decision or effect | Main tradeoff |
| --- | --- | --- |
| MRV | Select the variable with the fewest currently legal values | Extra checks can expose failure earlier |
| Degree | Break MRV ties using the most unassigned neighbors | Prioritize wider influence |
| LCV | Try values eliminating the fewest neighbor values | Extra checks preserve future options |
| FC | Prune incompatible values from unassigned neighbors | Detect local domain wipeout |
| MAC | Use AC-3 to propagate deletions through the graph | Stronger pruning costs more per node |

An arc X -> Y is consistent when each value of X has a compatible supporting
value in Y. AC-3 revises directed arcs and requeues affected incoming arcs after
a deletion. MAC applies this during search. None of these heuristics guarantees
fewer checks or faster execution on every instance.

## 5. Why it works and where it stops

Soundness: each accepted assignment satisfies constraints with assigned neighbors;
at a complete assignment, every binary constraint has been checked. FC and AC-3
remove only values that cannot extend the current branch to a solution.
Completeness: finite domains, exhaustive candidate exploration, sound pruning and
exact restoration ensure that no legal solution is skipped. A callback may reorder
candidates but must not omit them.

Arc consistency is not satisfiability. A triangle with two colors has support
across each edge, so initial AC-3 deletes nothing. Yet choosing either color at
one vertex forces both other vertices to the same color, violating their shared
edge. Search is still needed to establish the contradiction.

## 6. Complexity and verification

For n variables with at most d values each, the search tree has exponentially many
nodes in the worst case (O(d^n) for d >= 2), plus checking and inference costs per
node. Standard AC-3 costs O(e d^3) in the worst case for e directed arcs; MAC may
pay this repeatedly. Space beyond the stored model is O(nd + e) for domains,
restoration records, the active arc queue and recursion, with no list of all
solutions retained. Heuristics do not remove the general exponential worst case.

Measure attempted assignments, consistency-routine calls, propagation deletions,
and exhausted search nodes with no solution below them. Time is supplementary.
Known checks are 8-Queens: 92 solutions; Australia: 18 labeled colorings;
two-color triangle and three-color K4: zero. An independent verifier should
check complete assignments without reusing search logic.

## References

[1] P. Norvig. *csp.py*. Accessed: Nov. 26, 2026. [Online]. Available: [https://aima.cs.berkeley.edu/python/csp.html](https://aima.cs.berkeley.edu/python/csp.html)

[2] P. Norvig. "Solving Every Sudoku Puzzle." 2006. Accessed: Nov. 26, 2026. [Online]. Available: [https://norvig.com/sudoku.html](https://norvig.com/sudoku.html)

[3] CS5800 Project Team. *CS5800 CSP Solver*. (ver. 1.0.0, 2026). GitHub, private repository. Accessed: Nov. 26, 2026. [Online]. Available: [https://github.com/yikangliu823/cs5800-csp/blob/v1.0.0/csp/solver.py](https://github.com/yikangliu823/cs5800-csp/blob/v1.0.0/csp/solver.py)
