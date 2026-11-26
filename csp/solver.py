"""Deterministic backtracking, forward checking and AC-3 for binary CSPs."""

import collections
from collections import abc
import contextlib
import dataclasses
import itertools
import math
import random
import time
import types

from csp import csp as model

Value = model.Value
Domains = dict[str, set[Value]]
Check = abc.Callable[[str, Value, abc.Mapping[str, Value]], bool]
Prune = abc.Callable[[str, Value], None]
ValueOrderer = abc.Callable[
    [
        str,
        abc.Mapping[str, Value],
        abc.Mapping[str, frozenset[Value]],
        tuple[Value, ...],
    ],
    abc.Iterable[Value],
]

CONFIGS = {
    "C0": dict(select="static", order="static", infer="none"),
    "C1": dict(select="mrv", order="static", infer="none"),
    "C2": dict(select="mrv+degree", order="static", infer="none"),
    "C3": dict(select="mrv+degree", order="static", infer="fc"),
    "C4": dict(select="mrv+degree", order="static", infer="mac"),
    "C5": dict(select="mrv+degree", order="lcv", infer="mac"),
}


@dataclasses.dataclass
class Stats:
    """A search outcome, including partial measurements on a timeout.

    Attributes:
        solved: Whether at least one solution was found.
        solution: First solution, or None if none was found.
        backtracks: Exhausted variable nodes with no solution below them.
        assignments: Candidate values attempted in the search loop.
        constraint_checks: Solver calls to the model's consistency method.
        values_pruned: Individual domain values removed by FC or MAC.
        seconds: Elapsed solver time, in seconds.
        solution_count: Solutions found before search returned.
        status: One of solved, unsatisfiable or timeout.
        complete: Whether the requested search finished.
        orderer_calls: Calls to the custom value-ordering callback.
        orderer_seconds: Time spent in that callback and reading its result.
    """

    solved: bool = False
    solution: dict[str, Value] | None = None
    backtracks: int = 0
    assignments: int = 0
    constraint_checks: int = 0
    values_pruned: int = 0
    seconds: float = 0.0
    solution_count: int = 0
    status: str = "unsatisfiable"
    complete: bool = False
    orderer_calls: int = 0
    orderer_seconds: float = 0.0


@dataclasses.dataclass
class AC3Result:
    """Remaining domains and operation counts after AC-3 propagation.

    Attributes:
        consistent: Whether every remaining domain is nonempty.
        domains: Independently owned sets after propagation.
        constraint_checks: Support pairs tested.
        values_pruned: Individual values deleted.
    """

    consistent: bool
    domains: Domains
    constraint_checks: int
    values_pruned: int


class _DeadlineError(Exception):
    """The solver observed its own deadline."""


def _ordered_neighbors(csp: model.CSP) -> dict[str, list[str]]:
    return {
        name: [other for other in csp.variables if other in csp.neighbors[name]]
        for name in csp.variables
    }


def _ac3(
    neighbors: dict[str, list[str]],
    domains: Domains,
    check: Check,
    prune: Prune,
    tick: abc.Callable[[], None],
) -> bool:
    """Revise arcs in FIFO order until all are stable or a domain is empty."""
    if any(not values for values in domains.values()):
        return False
    queue = collections.deque(
        (name, other)
        for name, adjacent in neighbors.items()
        for other in adjacent
    )
    pending = set(queue)
    while queue:
        tick()
        source, target = queue.popleft()
        pending.remove((source, target))
        changed = False
        supports = model.ordered(domains[target])
        for value in model.ordered(domains[source]):
            if not any(
                check(source, value, {target: other}) for other in supports
            ):
                prune(source, value)
                changed = True
        if changed:
            if not domains[source]:
                return False
            for other in neighbors[source]:
                arc = (other, source)
                if other != target and arc not in pending:
                    queue.append(arc)
                    pending.add(arc)
    return True


def ac3(
    csp: model.CSP,
    *,
    domains: abc.Mapping[str, abc.Iterable[Value]] | None = None,
) -> AC3Result:
    """Enforce arc consistency on a fresh copy of the supplied domains.

    Args:
        csp: Binary constraint model.
        domains: Optional subsets of the model domains, covering all variables.

    Returns:
        The remaining domains, their consistency flag, and operation counts.

    Raises:
        ValueError: A domain contains invalid values or violates the model.
    """
    if domains is None:
        current = {name: values.copy() for name, values in csp.domains.items()}
    else:
        current = {
            name: model.copy_domain(values) for name, values in domains.items()
        }
        if current.keys() != csp.domains.keys() or any(
            not values <= csp.domains[name] for name, values in current.items()
        ):
            raise ValueError("Domains must be subsets covering all variables")
    stats = AC3Result(True, current, 0, 0)

    def check(
        name: str, value: Value, partial: abc.Mapping[str, Value]
    ) -> bool:
        stats.constraint_checks += 1
        return csp.consistent(name, value, partial)

    def prune(name: str, value: Value) -> None:
        current[name].remove(value)
        stats.values_pruned += 1

    stats.consistent = _ac3(
        _ordered_neighbors(csp), current, check, prune, lambda: None
    )
    return stats


class _Search:
    """Mutable state owned by one backtracking invocation."""

    def __init__(
        self,
        csp: model.CSP,
        select: str,
        order: str,
        infer: str,
        count_all: bool,
        seed: int,
        value_orderer: ValueOrderer | None,
        deadline: float | None,
    ) -> None:
        self.csp = csp
        self.select = select
        self.order = order
        self.infer = infer
        self.count_all = count_all
        self.rng = random.Random(seed)
        self.value_orderer = value_orderer
        self.deadline = deadline
        self.stats = Stats()
        self.assignment: dict[str, Value] = {}
        self.domains = {
            name: values.copy() for name, values in csp.domains.items()
        }
        self.neighbors = _ordered_neighbors(csp)

    def tick(self) -> None:
        if self.deadline is not None and time.perf_counter() >= self.deadline:
            raise _DeadlineError

    def check(
        self, name: str, value: Value, partial: abc.Mapping[str, Value]
    ) -> bool:
        self.tick()
        self.stats.constraint_checks += 1
        return self.csp.consistent(name, value, partial)

    def choose_variable(self) -> str:
        unassigned = [
            name for name in self.csp.variables if name not in self.assignment
        ]
        if self.select == "static":
            return unassigned[0]

        def priority(name: str) -> tuple[int, int]:
            size = sum(
                self.check(name, value, self.assignment)
                for value in model.ordered(self.domains[name])
            )
            degree = 0
            if self.select == "mrv+degree":
                degree = sum(
                    other not in self.assignment
                    for other in self.neighbors[name]
                )
            return size, -degree

        return min(unassigned, key=priority)

    def candidate_values(self, name: str) -> list[Value]:
        values = model.ordered(self.domains[name])
        if self.value_orderer is not None:
            return self.callback_values(name, values, self.value_orderer)
        if self.order == "random":
            self.rng.shuffle(values)
        elif self.order == "lcv":

            def conflicts(value: Value) -> int:
                return sum(
                    not self.check(other, candidate, {name: value})
                    for other in self.neighbors[name]
                    if other not in self.assignment
                    for candidate in model.ordered(self.domains[other])
                )

            values.sort(key=conflicts)
        return values

    def callback_values(
        self, name: str, values: list[Value], callback: ValueOrderer
    ) -> list[Value]:
        assignment = types.MappingProxyType(dict(self.assignment))
        domains = types.MappingProxyType(
            {var: frozenset(self.domains[var]) for var in self.csp.variables}
        )
        started = time.perf_counter()
        self.stats.orderer_calls += 1
        error = "Value orderer must return an exact candidate permutation"
        try:
            response = callback(name, assignment, domains, tuple(values))
            try:
                iterator = iter(response)
            except TypeError as exc:
                raise ValueError(error) from exc
            proposed = list(itertools.islice(iterator, len(values) + 1))
        finally:
            self.stats.orderer_seconds += time.perf_counter() - started
        self.tick()
        if (
            len(proposed) != len(values)
            or any(type(value) not in (int, str) for value in proposed)
            or set(proposed) != self.domains[name]
        ):
            raise ValueError(error)
        return proposed

    def infer_domains(self, name: str, value: Value, prune: Prune) -> bool:
        if self.infer == "mac":
            # Givens may never have been propagated, so begin with every arc.
            return _ac3(
                self.neighbors, self.domains, self.check, prune, self.tick
            )
        if self.infer == "fc":
            for other in self.neighbors[name]:
                if other in self.assignment:
                    continue
                for candidate in model.ordered(self.domains[other]):
                    if not self.check(other, candidate, {name: value}):
                        prune(other, candidate)
                if not self.domains[other]:
                    return False
        return True

    @contextlib.contextmanager
    def assigned(self, name: str, value: Value) -> abc.Iterator[Prune]:
        """Restore this assignment and its pruned values on exit."""
        prior = self.domains[name]
        self.assignment[name] = value
        self.domains[name] = {value}
        removed: list[tuple[str, Value]] = []

        def prune(other: str, candidate: Value) -> None:
            self.domains[other].remove(candidate)
            removed.append((other, candidate))
            self.stats.values_pruned += 1

        try:
            yield prune
        finally:
            for other, candidate in reversed(removed):
                self.domains[other].add(candidate)
            self.domains[name] = prior
            del self.assignment[name]

    def visit(self) -> bool:
        self.tick()
        if len(self.assignment) == len(self.csp.variables):
            self.stats.solution_count += 1
            if self.stats.solution is None:
                self.stats.solution = dict(self.assignment)
            return True
        name = self.choose_variable()
        found = False
        for value in self.candidate_values(name):
            self.tick()
            self.stats.assignments += 1
            if not self.check(name, value, self.assignment):
                continue
            with self.assigned(name, value) as prune:
                if self.infer_domains(name, value, prune) and self.visit():
                    found = True
                    if not self.count_all:
                        return True
        if not found:
            self.tick()
            self.stats.backtracks += 1
        return found


def backtrack(
    csp: model.CSP,
    *,
    select: str = "static",
    order: str = "static",
    infer: str = "none",
    count_all: bool = False,
    seed: int = 0,
    value_orderer: ValueOrderer | None = None,
    timeout: float | None = None,
) -> Stats:
    """Search a finite binary CSP without modifying its input domains.

    Args:
        csp: Model to solve. Its constraint must be pure and symmetric.
        select: Variable selection: static, mrv, or mrv+degree.
        order: Candidate order: static, lcv, or seeded random.
        infer: Propagation after assignment: none, fc, or mac.
        count_all: Enumerate every solution when true.
        seed: Seed for the private random generator used by random ordering.
        value_orderer: Optional permutation callback for static ordering.
        timeout: Cooperative wall-clock limit in seconds, or None.

    Returns:
        Search status, the first solution, counts, and elapsed time.

    Raises:
        ValueError: A configuration or callback result is invalid.
        Exception: Exceptions raised by the callback or constraint propagate.
    """
    if (
        select not in ("static", "mrv", "mrv+degree")
        or order not in ("static", "lcv", "random")
        or infer not in ("none", "fc", "mac")
    ):
        raise ValueError("Unknown configuration")
    if timeout is not None and (not math.isfinite(timeout) or timeout < 0):
        raise ValueError("Timeout must be finite and nonnegative")
    if value_orderer is not None and (
        not callable(value_orderer) or order != "static"
    ):
        raise ValueError("Use order=static with a callable value_orderer")
    started = time.perf_counter()
    deadline = None if timeout is None else started + timeout
    search = _Search(
        csp, select, order, infer, count_all, seed, value_orderer, deadline
    )
    stats = search.stats
    try:
        search.visit()
        search.tick()
    except _DeadlineError:
        stats.status = "timeout"
    else:
        stats.complete = True
        stats.status = "solved" if stats.solution_count else "unsatisfiable"
    stats.seconds = time.perf_counter() - started
    stats.solved = stats.solution is not None
    return stats
