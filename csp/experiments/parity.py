"""Export deterministic reference models and counters for the browser port."""

import dataclasses
import json
import pathlib

from csp import csp
from csp import problems
from csp import solver


def main() -> None:
    """Write the five reference instances and six configurations to JSON."""
    instances = (
        ("australia", problems.australia(), "different"),
        ("nqueens8", problems.nqueens(8), "queens"),
        ("triangle2", problems.triangle2(), "different"),
        ("k4", problems.k4_3color(), "different"),
        ("random_5_6_3_7", problems.random_graph(5, 6, 3, 7), "different"),
    )
    records = []
    for name, model, constraint in instances:
        results = {}
        for label, config in solver.CONFIGS.items():
            stats = dataclasses.asdict(solver.backtrack(model, **config))
            del stats["seconds"], stats["orderer_seconds"]
            results[label] = stats
        records.append(
            {
                "instance": name,
                "variables": model.variables,
                "domains": {
                    var: csp.ordered(model.domains[var])
                    for var in model.variables
                },
                "neighbors": {
                    var: [
                        other
                        for other in model.variables
                        if other in model.neighbors[var]
                    ]
                    for var in model.variables
                },
                "constraint": constraint,
                "configs": solver.CONFIGS,
                "results": results,
            }
        )
    output = pathlib.Path("results")
    output.mkdir(exist_ok=True)
    (output / "parity.json").write_text(
        json.dumps(records, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
