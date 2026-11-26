# Constraint Satisfaction with Backtracking

Draft shared algorithm handbook. Intended as a two-page handout; the companion
PDF fixes the page layout. Group review is required before submission.

## 1. What problem are we solving?

A constraint satisfaction problem (CSP) consists of variables, a finite domain
for each variable, and constraints specifying compatible combinations. The goal
is a complete assignment satisfying every constraint. In map coloring, variables
are regions, domains are colors, and adjacent regions must have different colors.
In N-Queens, one variable denotes each column; values are rows, with row and
diagonal conflicts forbidden.

## 2. Backtracking search

Choose an unassigned variable and try its values one at a time. Reject any value
that conflicts with an assigned neighbor. After a consistent choice, optionally
propagate constraints and recurse. If the branch has no solution, undo its domain
changes and assignment before trying another value. Return a complete assignment
when found; exhaustion of every branch proves there is no solution.

```text
SEARCH(assignment, domains):
    if every variable is assigned: return success
    choose an unassigned variable X
    for each value v in the chosen order:
        if X = v is consistent with assignment:
            save changes; assign X = v
            if propagation succeeds and SEARCH succeeds:
                return success
            restore domains; remove X from assignment
    return failure
```

Enumeration uses the same search but continues after each solution. Correct
restoration is essential: pruning in one branch cannot remove choices from a
sibling branch. Finite domains and trying every candidate preserve completeness.

## 3. A small propagation example

Let A-B-C be a chain, each with domain {red, blue}, and require different colors
on each edge. Choose A = red. Forward checking removes red from B, leaving B = blue.
MAC also revises C against B and removes blue from C, leaving C = red. Undoing the
choice restores both domains. This example illustrates propagation; it is not an
experimental performance measurement.

## 4. Choosing the next step

| Technique | Decision or effect | Main tradeoff |
| --- | --- | --- |
| MRV | Select the fewest currently legal values | Spend checks to expose difficult choices early |
| Degree | Break MRV ties using most unassigned neighbors | Prioritize choices affecting more variables |
| LCV | Try values eliminating the fewest neighbor values | Spend checks to preserve future options |
| FC | Remove incompatible values from unassigned neighbors | Detect local domain wipeout early |
| MAC with AC-3 | Propagate unsupported-value deletions across arcs | Stronger propagation with more work per node |

An arc X -> Y is consistent when every current value of X has at least one
compatible value in Y. AC-3 repeatedly revises arcs; a deletion schedules affected
incoming arcs again. MAC maintains this property during backtracking search.

## 5. Propagation is not a proof of satisfiability

A triangle with two colors is arc-consistent: each color has the other color as
support across every edge, so initial AC-3 removes zero values. It is nevertheless
unsatisfiable. Giving the first vertex red forces both other vertices blue, but
those vertices are adjacent. Search detects the contradiction. Nonempty domains
after AC-3 do not guarantee a global solution.

## 6. Cost and verification

With n variables and at most d values, backtracking may explore exponentially many
assignments, on the order of d^n in the worst case, with additional work for checks
and inference. Standard AC-3 has an O(e d^3) worst-case bound for e directed arcs.
Heuristics change search order, not the worst-case exponential nature of general
CSP solving. LCV or MAC can reduce failures yet increase total checking work.

Our four deterministic measures are attempted assignments, calls to the
consistency routine, values deleted by propagation, and exhausted search nodes
whose subtree contains no solution. Elapsed time is supplementary. Known checks
include 8-Queens = 92 placements, Australia = 18 labeled colorings, and zero
solutions for a two-color triangle or three-color K4. An independent verifier
should inspect every returned assignment without reusing search logic.

## References

Russell and Norvig, *Artificial Intelligence: A Modern Approach*, constraint
satisfaction chapter; [companion code](https://aima.cs.berkeley.edu/python/csp.html).
Peter Norvig, [Solving Every Sudoku Puzzle](https://norvig.com/sudoku.html).
Project-specific operational details: [API contract](API.md).
