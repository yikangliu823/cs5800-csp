"""Finite binary constraint models with deterministic ordering."""

from collections.abc import Callable, Iterable, Mapping
import dataclasses

Value = int | str
Constraint = Callable[[str, Value, str, Value], bool]


def different(x: str, a: Value, y: str, b: Value) -> bool:
    """Return whether the two variables have different values."""
    del x, y  # Inequality is independent of variable names.
    return a != b


def ordered(values: Iterable[Value]) -> list[Value]:
    """Sort integers numerically, followed by strings in Unicode order."""
    return sorted(values, key=lambda value: (isinstance(value, str), value))


def copy_domain(values: Iterable[Value]) -> set[Value]:
    """Copy a domain, checking each value before equal values can collapse."""
    result = set()
    for value in values:
        if type(value) not in (int, str):
            raise ValueError("Values must be integers or strings")
        result.add(value)
    return result


@dataclasses.dataclass
class CSP:
    """A finite CSP with a symmetric binary relation on each neighbor edge.

    Attributes:
        variables: Unique names in search and tie-breaking order.
        domains: Finite sets of integers or strings, indexed by variable.
        neighbors: Undirected adjacency sets without self-edges.
        constraint: A pure predicate on two neighboring variable/value pairs.
        metadata: Optional generator-specific facts about the instance.
    """

    variables: list[str]
    domains: dict[str, set[Value]]
    neighbors: dict[str, set[str]]
    constraint: Constraint = different
    metadata: dict[str, object] = dataclasses.field(default_factory=dict)

    def __post_init__(self) -> None:
        self.variables = list(self.variables)
        if not all(isinstance(name, str) for name in self.variables):
            raise ValueError("Variables must be unique strings")
        names = set(self.variables)
        if len(names) != len(self.variables):
            raise ValueError("Variables must be unique strings")
        if set(self.domains) != names or set(self.neighbors) != names:
            raise ValueError("Domains and neighbors must cover all variables")
        self.domains = {
            name: copy_domain(self.domains[name]) for name in self.variables
        }
        self.neighbors = {
            name: set(self.neighbors[name]) for name in self.variables
        }
        for name, adjacent in self.neighbors.items():
            if name in adjacent or not adjacent <= names:
                raise ValueError("Unknown neighbor or self edge")
            if any(name not in self.neighbors[other] for other in adjacent):
                raise ValueError("Neighbor graph must be symmetric")

    def consistent(
        self, var: str, val: Value, assignment: Mapping[str, Value]
    ) -> bool:
        """Check assigned neighbors in order and stop on the first conflict."""
        neighbors = self.neighbors[var]
        # FC, LCV and AC-3 query a single possible neighbor at a time.
        if len(assignment) == 1:
            other = next(iter(assignment))
            return other not in neighbors or self.constraint(
                var, val, other, assignment[other]
            )
        return all(
            self.constraint(var, val, other, assignment[other])
            for other in self.variables
            if other in neighbors and other in assignment
        )
