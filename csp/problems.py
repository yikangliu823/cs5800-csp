"""Reproducible CSP generators and local benchmark instances."""

from collections.abc import Iterable
import itertools
import json
import pathlib
import random

from csp import csp


def _integer(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def graph_coloring(
    variables: Iterable[str], edges: Iterable[tuple[str, str]], k: int
) -> csp.CSP:
    """Build a graph whose neighboring vertices must take different colors."""
    if not _integer(k) or k < 1:
        raise ValueError("k must be positive")
    names = list(variables)
    neighbors: dict[str, set[str]] = {name: set() for name in names}
    for first, second in edges:
        if first not in neighbors or second not in neighbors or first == second:
            raise ValueError("Invalid edge")
        neighbors[first].add(second)
        neighbors[second].add(first)
    return csp.CSP(
        names,
        {name: set(range(k)) for name in names},
        neighbors,
        metadata={"family": "coloring"},
    )


def australia() -> csp.CSP:
    """Return the seven-region, three-color Australia map."""
    return graph_coloring(
        ["WA", "NT", "Q", "SA", "NSW", "V", "T"],
        [
            ("WA", "NT"),
            ("WA", "SA"),
            ("NT", "SA"),
            ("NT", "Q"),
            ("SA", "Q"),
            ("SA", "NSW"),
            ("SA", "V"),
            ("Q", "NSW"),
            ("NSW", "V"),
        ],
        3,
    )


def nqueens(n: int) -> csp.CSP:
    """Place one queen per column, avoiding shared rows and diagonals."""
    if not _integer(n) or n < 1:
        raise ValueError("n must be positive")
    names = [f"Q{index}" for index in range(n)]
    columns = {name: index for index, name in enumerate(names)}

    def compatible(first: str, row: int, second: str, other_row: int) -> bool:
        return row != other_row and abs(row - other_row) != abs(
            columns[first] - columns[second]
        )

    return csp.CSP(
        names,
        {name: set(range(n)) for name in names},
        {name: set(names) - {name} for name in names},
        compatible,
        {"family": "nqueens", "n": n},
    )


def random_graph(n: int, m: int, k: int, seed: int = 0) -> csp.CSP:
    """Sample m distinct undirected edges over n vertices using a local seed."""
    if (
        not _integer(n)
        or not _integer(m)
        or n < 0
        or not 0 <= m <= n * (n - 1) // 2
    ):
        raise ValueError("Require n >= 0 and 0 <= m <= n(n-1)/2")
    names = [f"v{index}" for index in range(n)]
    pairs = list(itertools.combinations(names, 2))
    return graph_coloring(names, random.Random(seed).sample(pairs, m), k)


def triangle2() -> csp.CSP:
    """Return the arc-consistent, unsatisfiable two-color triangle."""
    names = ["A", "B", "C"]
    return graph_coloring(names, itertools.combinations(names, 2), 2)


def k4_3color() -> csp.CSP:
    """Return the complete graph on four vertices with three colors."""
    names = ["A", "B", "C", "D"]
    return graph_coloring(names, itertools.combinations(names, 2), 3)


def sudoku_grid(grid: str, box: int = 3) -> csp.CSP:
    """Convert a row-major Sudoku grid into row, column and box inequalities.

    Args:
        grid: Cell digits with dots or zeros for blanks. Whitespace is ignored.
        box: Side length of a box, either 2 or 3.

    Returns:
        A 4-by-4 or 9-by-9 Sudoku model with singleton domains for its clues.

    Raises:
        ValueError: The box size, grid length or a cell symbol is invalid.
    """
    if not _integer(box) or box not in (2, 3):
        raise ValueError("Supported boxes are 2 and 3")
    size = box * box
    grid = "".join(str(grid).split())
    symbols = set(".0") | {str(digit) for digit in range(1, size + 1)}
    if len(grid) != size * size or not set(grid) <= symbols:
        raise ValueError("Invalid Sudoku grid")
    names = [f"r{row}c{col}" for row in range(size) for col in range(size)]
    positions = {name: divmod(index, size) for index, name in enumerate(names)}

    def adjacent(first: str, second: str) -> bool:
        row, col = positions[first]
        other_row, other_col = positions[second]
        return first != second and (
            row == other_row
            or col == other_col
            or (row // box, col // box) == (other_row // box, other_col // box)
        )

    domains = {
        name: set(range(1, size + 1)) if cell in "0." else {int(cell)}
        for name, cell in zip(names, grid, strict=True)
    }
    neighbors = {
        name: {other for other in names if adjacent(name, other)}
        for name in names
    }
    return csp.CSP(
        names,
        domains,
        neighbors,
        metadata={"family": "sudoku", "box": box, "grid": grid},
    )


def sudoku(level: str = "easy", *, index: int = 0) -> csp.CSP:
    """Load zero-based puzzle index 0, 1 or 2 from the easy or hard dataset."""
    if (
        level not in ("easy", "hard")
        or not _integer(index)
        or not 0 <= index < 3
    ):
        raise ValueError("Use easy/hard and index 0, 1 or 2")
    path = pathlib.Path(__file__).parent / "data" / "sudoku.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return sudoku_grid(data[level][index])


def sudoku4() -> csp.CSP:
    """Return the fixed 4-by-4 Sudoku integration example."""
    return sudoku_grid("1004041001404001", box=2)


def usa48() -> csp.CSP:
    """Return the contiguous U.S. state boundaries, excluding point contacts."""
    boundaries = """AL: FL GA MS TN; AZ: CA NM NV UT; AR: LA MS MO OK TN TX;
    CA: NV OR; CO: KS NE NM OK UT WY; CT: MA NY RI; DE: MD NJ PA;
    FL: GA; GA: NC SC TN; ID: MT NV OR UT WA WY; IL: IN IA KY MO WI;
    IN: KY MI OH; IA: MN MO NE SD WI; KS: MO NE OK; KY: MO OH TN VA WV;
    LA: MS TX; ME: NH; MD: PA VA WV; MA: NH NY RI VT; MI: OH WI;
    MN: ND SD WI; MS: TN; MO: NE OK TN; MT: ND SD WY; NE: SD WY;
    NV: OR UT; NH: VT; NJ: NY PA; NM: OK TX; NY: PA VT; NC: SC TN VA;
    ND: SD; OH: PA WV; OK: TX; OR: WA; PA: WV; SD: WY; TN: VA;
    UT: WY; VA: WV; WA: ; WI: ; WV: ; WY: ; RI: ; SC: ; TX: ; VT: """
    edges = []
    names = set()
    for part in boundaries.split(";"):
        name, others = part.strip().split(":")
        names.add(name)
        for other in others.split():
            names.add(other)
            edges.append((name, other))
    return graph_coloring(sorted(names), edges, 4)
