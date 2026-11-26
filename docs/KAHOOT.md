# Two quiz questions

Draft for the whole group. Both questions allow 15 seconds. Confirm wording with
the group before sending to the teaching assistant.

## Question 1

In backtracking search, what does the MRV heuristic choose next?

- A. The variable with the most currently legal values
- B. The variable with the fewest currently legal values
- C. The value that appears most often
- D. A variable chosen uniformly at random

**Correct answer: B.** MRV focuses on the most constrained unassigned variable,
which can expose a failure earlier. It does not guarantee a faster solution.

## Question 2

True or false: If AC-3 finishes with every domain nonempty, the CSP must have a
complete solution.

- A. True
- B. False

**Correct answer: B.** A triangle with two colors is arc-consistent but has no
valid coloring. Arc consistency is a local property, not a global existence proof.
