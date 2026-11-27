"""Independent verification of finite binary CSP results.

This module shares no code with the search it judges. It never imports
``csp.solver`` and never calls ``CSP.consistent``: it reads only a model's
data (``variables``, ``domains``, ``neighbors``) and its binary predicate
``constraint``. A defect in search, propagation or the consistency routine
therefore cannot hide inside the code that checks the answers.

Three layers, from cheapest to most independent:

1. ``verify`` and ``violations`` test one complete assignment against every
   constraint.
2. ``brute_force_count`` and ``brute_force_solutions`` enumerate the whole
   Cartesian product of the domains, with no search order and no pruning.
3. ``external_count`` and ``external_solve`` give the same instance to a
   third-party solver: OR-Tools CP-SAT or python-constraint.

Layers 1 and 2 need only the standard library. Layer 3 imports its optional
library inside the call, so importing this module never requires it.
``arc_consistent`` and ``arc_closure`` judge a propagation run from the
definition of arc consistency.
"""

from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
import dataclasses
import functools
import importlib.util
import itertools
import math
from typing import Protocol

Value = int | str
Assignment = dict[str, Value]

# 8-Queens has 8**8 = 16,777,216 complete assignments, the largest required.
DEFAULT_MAX_ASSIGNMENTS = 20_000_000
# External solvers and the importable package that provides each of them.
BACKENDS = {"cpsat": "ortools", "python-constraint": "constraint"}


class Model(Protocol):
    """The read-only view of a CSP that verification depends on."""

    @property
    def variables(self) -> Sequence[str]:
        """Unique variable names in declared order."""

    @property
    def domains(self) -> Mapping[str, Collection[Value]]:
        """Initial values of every variable."""

    @property
    def neighbors(self) -> Mapping[str, Collection[str]]:
        """Variables sharing a binary constraint with each variable."""

    @property
    def constraint(self) -> Callable[[str, Value, str, Value], bool]:
        """Whether two neighboring variable/value pairs are compatible."""


@dataclasses.dataclass(frozen=True)
class Violation:
    """One reason an assignment is not a solution.

    Attributes:
        kind: One of format, missing, unknown, domain or constraint.
        variables: The variable concerned, or both ends of a violated edge.
        values: The offending values, aligned with the variables.
    """

    kind: str
    variables: tuple[str, ...] = ()
    values: tuple[object, ...] = ()

    def __str__(self) -> str:
        if self.kind == "format":
            return f"assignment is not a mapping: {self.values[0]!r}"
        if self.kind == "missing":
            return f"{self.variables[0]} is unassigned"
        if self.kind == "unknown":
            return f"{self.variables[0]} is not a variable of this problem"
        pairs = [
            f"{name}={value!r}"
            for name, value in zip(self.variables, self.values, strict=True)
        ]
        if self.kind == "domain":
            return f"{pairs[0]} is outside its domain"
        return f"{pairs[0]} and {pairs[1]} violate their constraint"


def _member(value: object, domain: Collection[Value]) -> bool:
    """Test membership by exact type, so True, 1.0 and "1" never equal 1."""
    return type(value) in (int, str) and any(
        type(member) is type(value) and member == value for member in domain
    )


def _ordered(values: Collection[Value]) -> list[Value]:
    """Sort integers ascending, followed by strings in code-point order."""
    return sorted(values, key=lambda value: (isinstance(value, str), value))


def _edges(csp: Model) -> list[tuple[str, str]]:
    """List every constrained pair once, in declared variable order."""
    return [
        (first, second)
        for first, second in itertools.combinations(csp.variables, 2)
        if second in csp.neighbors[first] or first in csp.neighbors[second]
    ]


def _satisfied(csp: Model, first: str, second: str, a: Value, b: Value) -> bool:
    """Evaluate the edge first=a, second=b in both argument orders."""
    check = csp.constraint
    return bool(check(first, a, second, b)) and bool(check(second, b, first, a))


def violations(csp: Model, assignment: object) -> list[Violation]:
    """List every reason the assignment fails to be a complete solution.

    The checks are: the assignment is a mapping; every variable is assigned;
    no other key is present; each value belongs to its variable's initial
    domain with the exact same type; and every constrained pair satisfies
    the model's predicate in both argument orders. A pair is tested only
    when both of its values are legal domain members.

    Args:
        csp: Model whose initial domains and constraints define a solution.
        assignment: Candidate solution, usually a variable-to-value mapping.

    Returns:
        All violations in a deterministic order; empty for a solution.
    """
    if not isinstance(assignment, Mapping):
        return [Violation("format", values=(assignment,))]
    names = list(csp.variables)
    known = set(names)
    found = [
        Violation("missing", (name,))
        for name in names
        if name not in assignment
    ]
    found.extend(
        Violation("unknown", (str(key),), (assignment[key],))
        for key in assignment
        if key not in known
    )
    legal = set()
    for name in names:
        if name not in assignment:
            continue
        if _member(assignment[name], csp.domains[name]):
            legal.add(name)
        else:
            found.append(Violation("domain", (name,), (assignment[name],)))
    for first, second in _edges(csp):
        if first not in legal or second not in legal:
            continue
        a, b = assignment[first], assignment[second]
        if not _satisfied(csp, first, second, a, b):
            found.append(Violation("constraint", (first, second), (a, b)))
    return found


def verify(csp: Model, assignment: object) -> bool:
    """Return whether the assignment is a complete solution of the model."""
    return not violations(csp, assignment)


def search_space(csp: Model) -> int:
    """Count the complete assignments: the product of all domain sizes."""
    return math.prod(len(csp.domains[name]) for name in csp.variables)


def brute_force_solutions(
    csp: Model, *, max_assignments: int = DEFAULT_MAX_ASSIGNMENTS
) -> Iterator[Assignment]:
    """Enumerate every solution by testing every complete assignment.

    Each edge is first tabulated into its set of satisfying value pairs by
    calling the predicate on every pair of domain values. Every element of
    the Cartesian product of the domains is then tested against every table.
    Nothing is pruned and no partial assignment is ever extended, so the
    result does not depend on any search or propagation logic.

    Args:
        csp: Model to enumerate. Intended for at most eight variables.
        max_assignments: Refuse larger Cartesian products.

    Returns:
        An iterator over all solutions, in canonical value order.

    Raises:
        ValueError: The Cartesian product exceeds max_assignments.
    """
    size = search_space(csp)
    if size > max_assignments:
        raise ValueError(
            f"{size} complete assignments exceed the limit {max_assignments}"
        )
    names = list(csp.variables)
    position = {name: index for index, name in enumerate(names)}
    tables = [
        (
            position[first],
            position[second],
            {
                (a, b)
                for a in csp.domains[first]
                for b in csp.domains[second]
                if _satisfied(csp, first, second, a, b)
            },
        )
        for first, second in _edges(csp)
    ]
    domains = [_ordered(csp.domains[name]) for name in names]

    def generate() -> Iterator[Assignment]:
        for values in itertools.product(*domains):
            for left, right, allowed in tables:
                if (values[left], values[right]) not in allowed:
                    break
            else:
                yield dict(zip(names, values, strict=True))

    return generate()


def brute_force_count(
    csp: Model, *, max_assignments: int = DEFAULT_MAX_ASSIGNMENTS
) -> int:
    """Count all solutions exhaustively; see brute_force_solutions."""
    return sum(
        1 for _ in brute_force_solutions(csp, max_assignments=max_assignments)
    )


def arc_consistent(
    csp: Model, domains: Mapping[str, Collection[Value]] | None = None
) -> bool:
    """Return whether every value has a partner across each of its edges.

    This is the definition of arc consistency, tested directly instead of by
    running a propagation algorithm: for both directions of every edge, each
    remaining value of one variable must be compatible with at least one
    remaining value of the other. It says nothing about satisfiability.

    Args:
        csp: Model whose edges and predicate define compatibility.
        domains: Remaining values per variable; default: the initial domains.
    """
    current = csp.domains if domains is None else domains
    return all(
        any(_satisfied(csp, here, there, a, b) for b in current[there])
        for first, second in _edges(csp)
        for here, there in ((first, second), (second, first))
        for a in current[here]
    )


def arc_closure(csp: Model) -> dict[str, set[Value]]:
    """Compute the largest arc-consistent subdomains from the definition.

    Every value without a partner across one of its edges is deleted, and
    the whole model is scanned again until a full pass deletes nothing.
    There is no queue and no bookkeeping. The result is unique: a correct
    arc-consistency algorithm must return exactly these domains, unless
    one of them is empty, in which case it may stop at the first wipeout.

    Returns:
        The remaining values of every variable; an empty set is a wipeout.
    """
    current = {name: set(csp.domains[name]) for name in csp.variables}
    edges = _edges(csp)
    changed = True
    while changed:
        changed = False
        for first, second in edges:
            for here, there in ((first, second), (second, first)):
                unsupported = {
                    a
                    for a in current[here]
                    if not any(
                        _satisfied(csp, here, there, a, b)
                        for b in current[there]
                    )
                }
                if unsupported:
                    current[here] -= unsupported
                    changed = True
    return current


def available_backends() -> list[str]:
    """Name the external solvers whose library is installed."""
    return [
        name
        for name, module in BACKENDS.items()
        if importlib.util.find_spec(module) is not None
    ]


def _cpsat(csp: Model, limit: int | None) -> list[Assignment]:
    """Enumerate solutions with CP-SAT from a table of pairs per edge."""
    # The library is optional; only this layer needs it.
    # pylint: disable-next=import-outside-toplevel
    from ortools.sat.python import cp_model

    names = list(csp.variables)
    values = {name: _ordered(csp.domains[name]) for name in names}
    model = cp_model.CpModel()
    # Each variable holds an index into its sorted values, which may be text.
    variables = {
        name: model.new_int_var(0, len(values[name]) - 1, name)
        for name in names
    }
    for first, second in _edges(csp):
        table = [
            (left, right)
            for left, a in enumerate(values[first])
            for right, b in enumerate(values[second])
            if _satisfied(csp, first, second, a, b)
        ]
        if not table:
            return []
        model.add_allowed_assignments(
            [variables[first], variables[second]], table
        )
    found: list[Assignment] = []

    class Collector(cp_model.CpSolverSolutionCallback):
        """Store each reported solution and stop at the requested limit."""

        def on_solution_callback(self) -> None:
            found.append(
                {
                    name: values[name][self.value(variables[name])]
                    for name in names
                }
            )
            if limit is not None and len(found) >= limit:
                self.stop_search()

    engine = cp_model.CpSolver()
    engine.parameters.enumerate_all_solutions = True
    # Several workers would report the same solution more than once.
    engine.parameters.num_workers = 1
    status = engine.solve(model, Collector())
    exhausted = status in (cp_model.OPTIMAL, cp_model.INFEASIBLE)
    stopped = limit is not None and len(found) >= limit
    if not exhausted and not (stopped and status == cp_model.FEASIBLE):
        raise RuntimeError(f"CP-SAT ended as {engine.status_name(status)}")
    return found


def _python_constraint(csp: Model, limit: int | None) -> list[Assignment]:
    """Enumerate solutions with python-constraint from the predicate itself."""
    # The library is optional; only this layer needs it.
    # pylint: disable-next=import-outside-toplevel
    import constraint

    names = list(csp.variables)
    # The default solver differs between library versions; this one is
    # complete in all of them.
    problem = constraint.Problem(constraint.BacktrackingSolver())
    for name in names:
        problem.addVariable(name, _ordered(csp.domains[name]))
    for first, second in _edges(csp):
        problem.addConstraint(
            functools.partial(_satisfied, csp, first, second), (first, second)
        )
    return [
        {name: solution[name] for name in names}
        for solution in itertools.islice(problem.getSolutionIter(), limit)
    ]


def external_solutions(
    csp: Model, backend: str = "cpsat", *, limit: int | None = None
) -> list[Assignment]:
    """Solve the same instance with a third-party solver.

    The model is translated from its data alone. CP-SAT receives each edge
    as a table of satisfying value pairs; python-constraint receives a
    callback per edge. Only the encoding differs: both translations share
    the edge list, the value order and the two-direction predicate wrapper
    with the other layers, so a mistake in those helpers would not show up
    as a disagreement. It is exposed by the known-answer rows instead.
    A model with no variables has exactly the empty solution and a model
    with an empty domain has none; neither library can express those two
    cases, so they are answered here.

    Args:
        csp: Model to translate.
        backend: cpsat for OR-Tools CP-SAT, or python-constraint.
        limit: Stop after this many solutions. None enumerates them all.

    Returns:
        Distinct solutions. Fewer than limit means that the library proved
        no other solution exists.

    Raises:
        ValueError: The backend is unknown or the limit is below one.
        ImportError: The backend's library is not installed.
        RuntimeError: The library stopped early or repeated a solution.
    """
    if backend not in BACKENDS:
        raise ValueError(f"Unknown backend: {backend!r}")
    if limit is not None and limit < 1:
        raise ValueError("limit must be at least one")
    if importlib.util.find_spec(BACKENDS[backend]) is None:
        raise ImportError(f"{backend} needs the {BACKENDS[backend]} package")
    if not csp.variables:
        return [{}]
    if any(not csp.domains[name] for name in csp.variables):
        return []
    solve = _cpsat if backend == "cpsat" else _python_constraint
    found = solve(csp, limit)
    distinct = {
        tuple(solution[name] for name in csp.variables) for solution in found
    }
    if len(distinct) != len(found):
        raise RuntimeError(f"{backend} repeated a solution")
    return found


def external_count(
    csp: Model, backend: str = "cpsat", *, limit: int | None = None
) -> int:
    """Count solutions with a third-party solver, up to the limit."""
    return len(external_solutions(csp, backend, limit=limit))


def external_solve(csp: Model, backend: str = "cpsat") -> Assignment | None:
    """Return one solution from a third-party solver, or None if none exists."""
    found = external_solutions(csp, backend, limit=1)
    return found[0] if found else None
