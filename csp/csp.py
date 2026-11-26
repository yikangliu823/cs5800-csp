"""Finite binary constraint models; ordering is part of the public contract."""
from dataclasses import dataclass, field
from typing import Callable


def different(x, a, y, b):
    return a != b


def ordered(values):
    """Integers numerically, then strings by Unicode code point."""
    return sorted(values, key=lambda v: (0, v) if type(v) is int else (1, v))


@dataclass
class CSP:
    variables: list[str]
    domains: dict[str, set]
    neighbors: dict[str, set[str]]
    constraint: Callable = different
    metadata: dict = field(default_factory=dict)

    def __post_init__(self):
        self.variables = list(self.variables)
        keys = set(self.variables)
        if len(keys) != len(self.variables) or any(type(v) is not str for v in keys):
            raise ValueError('Variables must be unique strings')
        if set(self.domains) != keys or set(self.neighbors) != keys:
            raise ValueError('Domains and neighbors must cover exactly the variables')
        self.domains = {v: set(self.domains[v]) for v in self.variables}
        self.neighbors = {v: set(self.neighbors[v]) for v in self.variables}
        for v in self.variables:
            if any(type(x) not in (int, str) for x in self.domains[v]):
                raise ValueError('Values must be integers or strings (not booleans)')
            if v in self.neighbors[v] or not self.neighbors[v] <= keys:
                raise ValueError('Unknown neighbor or self edge')
            if any(v not in self.neighbors[w] for w in self.neighbors[v]):
                raise ValueError('Neighbor graph must be symmetric')

    def consistent(self, var, val, assignment):
        """Check against assigned neighbors in declared variable order."""
        return all(self.constraint(var, val, other, assignment[other])
                   for other in self.variables
                   if other in self.neighbors[var] and other in assignment)
