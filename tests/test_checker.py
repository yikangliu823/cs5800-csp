"""Tests for the independent checker: verification, enumeration, isolation."""

import ast
import importlib.util
import itertools
import pathlib
import subprocess
import sys
import tempfile
import textwrap
import types
import unittest
from unittest import mock

from csp import checker
from csp import csp
from csp import problems
from csp import solver

_CHECKER = pathlib.Path(checker.__file__)
_AUSTRALIA = {"WA": 0, "NT": 1, "SA": 2, "Q": 0, "NSW": 1, "V": 0, "T": 0}
_QUEENS = (0, 4, 7, 5, 2, 6, 1, 3)
# OEIS A000170: placements of n non-attacking queens, no symmetry reduction.
_QUEENS_COUNTS = {4: 2, 5: 10, 6: 4, 7: 40, 8: 92}
# Solved grid of the first easy puzzle as printed in Norvig's Sudoku essay.
_SUDOKU_EASY_1 = (
    "483921657967345821251876493548132976729564138"
    "136798245372689514814253769695417382"
)

_STANDALONE = textwrap.dedent(
    """
    import importlib.util
    import sys
    import types


    class Block:
        def find_spec(self, name, path=None, target=None):
            if name == "csp" or name.startswith("csp."):
                raise ImportError("checker imported " + name)


    sys.meta_path.insert(0, Block())
    spec = importlib.util.spec_from_file_location("standalone", sys.argv[1])
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    names = ["A", "B", "C"]
    triangle = types.SimpleNamespace(
        variables=names,
        domains={name: {0, 1} for name in names},
        neighbors={name: set(names) - {name} for name in names},
        constraint=lambda x, a, y, b: a != b,
    )
    assert module.brute_force_count(triangle) == 0
    assert not module.verify(triangle, {"A": 0, "B": 1, "C": 0})
    triangle.domains = {name: {0, 1, 2} for name in names}
    assert module.brute_force_count(triangle) == 6
    assert module.verify(triangle, {"A": 0, "B": 1, "C": 2})
    loaded = [name for name in sys.modules if name.split(".")[0] == "csp"]
    assert not loaded, loaded
    print("independent")
    """
)


def _ascending() -> csp.CSP:
    """Require x < y < z: exchanging the two values changes the verdict."""
    names = ["x", "y", "z"]
    rank = {name: index for index, name in enumerate(names)}

    def before(first: str, a: int, second: str, b: int) -> bool:
        return a < b if rank[first] < rank[second] else b < a

    return csp.CSP(
        names,
        {name: {0, 1, 2} for name in names},
        {"x": {"y"}, "y": {"x", "z"}, "z": {"y"}},
        before,
    )


def _queens(rows: tuple[int, ...]) -> dict[str, int]:
    return {f"Q{column}": row for column, row in enumerate(rows)}


def _small_models() -> list[tuple[str, csp.CSP]]:
    """Return models small enough to enumerate inside a unit test."""
    models = [
        ("australia", problems.australia()),
        ("triangle2", problems.triangle2()),
        ("k4_3color", problems.k4_3color()),
        ("sudoku4", problems.sudoku4()),
        ("empty", csp.CSP([], {}, {})),
        ("no_values", csp.CSP(["x"], {"x": set()}, {"x": set()})),
    ]
    models.extend((f"nqueens_{n}", problems.nqueens(n)) for n in (4, 5, 6))
    for seed in range(12):
        edges, colors = 5 + seed % 8, 2 + seed % 2
        name = f"random_6_{edges}_{colors}_{seed}"
        models.append((name, problems.random_graph(6, edges, colors, seed)))
    return models


class VerifyTests(unittest.TestCase):
    """Layer 1: one complete assignment against every constraint."""

    def test_accepts_hand_checked_solutions(self) -> None:
        self.assertTrue(checker.verify(problems.australia(), _AUSTRALIA))
        self.assertTrue(checker.verify(problems.nqueens(8), _queens(_QUEENS)))
        self.assertEqual(
            checker.violations(problems.australia(), _AUSTRALIA), []
        )
        self.assertTrue(checker.verify(csp.CSP([], {}, {}), {}))
        sudoku = problems.sudoku("easy", index=0)
        published = dict(
            zip(sudoku.variables, map(int, _SUDOKU_EASY_1), strict=True)
        )
        self.assertTrue(checker.verify(sudoku, published))
        # Swapping two cells of a row keeps the row valid but not the rest.
        swapped = published | {"r0c0": 8, "r0c1": 4}
        kinds = {item.kind for item in checker.violations(sudoku, swapped)}
        self.assertEqual(kinds, {"constraint"})
        # Overwriting a given clue leaves its singleton domain.
        clue = published | {"r0c2": 4}
        self.assertIn(
            "r0c2=4 is outside its domain",
            [str(item) for item in checker.violations(sudoku, clue)],
        )

    def test_reports_each_kind_of_violation(self) -> None:
        model = problems.australia()
        cases = {
            "missing": {k: v for k, v in _AUSTRALIA.items() if k != "T"},
            "unknown": {**_AUSTRALIA, "ACT": 0},
            "domain": {**_AUSTRALIA, "T": 3},
            "constraint": {**_AUSTRALIA, "NT": 0},
        }
        for kind, assignment in cases.items():
            with self.subTest(kind=kind):
                found = checker.violations(model, assignment)
                self.assertEqual({item.kind for item in found}, {kind})
                self.assertFalse(checker.verify(model, assignment))

    def test_names_every_broken_edge(self) -> None:
        found = checker.violations(
            problems.australia(), {**_AUSTRALIA, "NT": 0}
        )
        self.assertEqual(
            [str(item) for item in found],
            [
                "WA=0 and NT=0 violate their constraint",
                "NT=0 and Q=0 violate their constraint",
            ],
        )
        self.assertEqual(found[0].variables, ("WA", "NT"))
        self.assertEqual(found[0].values, (0, 0))

    def test_membership_requires_the_exact_type(self) -> None:
        model = problems.australia()
        for value in (True, 1.0, "1", None, [1], 1 + 0j):
            with self.subTest(value=value):
                found = checker.violations(model, {**_AUSTRALIA, "T": value})
                self.assertEqual([item.kind for item in found], ["domain"])
                self.assertEqual(found[0].variables, ("T",))

    def test_rejects_anything_that_is_not_a_mapping(self) -> None:
        model = problems.triangle2()
        for answer in (None, "no solution", [0, 1, 0], 7):
            with self.subTest(answer=answer):
                found = checker.violations(model, answer)
                self.assertEqual([item.kind for item in found], ["format"])
                self.assertIn("not a mapping", str(found[0]))

    def test_every_single_change_to_a_queens_solution_is_rejected(self) -> None:
        model = problems.nqueens(8)
        for column, row in itertools.product(range(8), repeat=2):
            if _QUEENS[column] == row:
                continue
            changed = _queens(_QUEENS) | {f"Q{column}": row}
            self.assertFalse(checker.verify(model, changed), (column, row))

    def test_string_values_and_declared_order(self) -> None:
        model = csp.CSP(
            ["b", "a"],
            {"b": {"red", "green"}, "a": {"red", "green"}},
            {"a": {"b"}, "b": {"a"}},
        )
        self.assertTrue(checker.verify(model, {"a": "red", "b": "green"}))
        found = checker.violations(model, {"a": "red", "b": "red"})
        self.assertEqual(found[0].variables, ("b", "a"))
        self.assertEqual(
            str(found[0]), "b='red' and a='red' violate their constraint"
        )

    def test_constraint_must_hold_in_both_argument_orders(self) -> None:
        model = types.SimpleNamespace(
            variables=["x", "y"],
            domains={"x": {0, 1}, "y": {0, 1}},
            neighbors={"x": {"y"}, "y": set()},
            constraint=lambda first, a, second, b: first == "x" or a != b,
        )
        self.assertFalse(checker.verify(model, {"x": 0, "y": 0}))
        self.assertTrue(checker.verify(model, {"x": 0, "y": 1}))
        self.assertEqual(checker.brute_force_count(model), 2)


class BruteForceTests(unittest.TestCase):
    """Layer 2: exhaustive enumeration with no search logic."""

    def test_published_counts(self) -> None:
        for n, expected in _QUEENS_COUNTS.items():
            if n == 8:
                continue  # Checked together with the solver below.
            with self.subTest(n=n):
                self.assertEqual(
                    checker.brute_force_count(problems.nqueens(n)), expected
                )
        self.assertEqual(checker.brute_force_count(problems.australia()), 18)
        self.assertEqual(checker.brute_force_count(problems.triangle2()), 0)
        self.assertEqual(checker.brute_force_count(problems.k4_3color()), 0)

    def test_empty_model_and_empty_domain(self) -> None:
        self.assertEqual(
            list(checker.brute_force_solutions(csp.CSP([], {}, {}))), [{}]
        )
        model = csp.CSP(
            ["x", "y"], {"x": set(), "y": {1}}, {"x": set(), "y": set()}
        )
        self.assertEqual(checker.brute_force_count(model), 0)

    def test_enumeration_is_exactly_what_verify_accepts(self) -> None:
        for name, model in _small_models():
            if checker.search_space(model) > 5000:
                continue
            with self.subTest(model=name):
                names = model.variables
                accepted = [
                    dict(zip(names, values, strict=True))
                    for values in itertools.product(
                        *(csp.ordered(model.domains[v]) for v in names)
                    )
                    if checker.verify(
                        model, dict(zip(names, values, strict=True))
                    )
                ]
                self.assertEqual(
                    list(checker.brute_force_solutions(model)), accepted
                )
                self.assertEqual(
                    checker.brute_force_count(model), len(accepted)
                )

    def test_refuses_an_oversized_product_before_iterating(self) -> None:
        self.assertEqual(checker.search_space(problems.nqueens(9)), 9**9)
        with self.assertRaises(ValueError):
            checker.brute_force_solutions(problems.nqueens(9))
        with self.assertRaises(ValueError):
            checker.brute_force_count(
                problems.australia(), max_assignments=2186
            )
        self.assertEqual(
            checker.brute_force_count(
                problems.australia(), max_assignments=2187
            ),
            18,
        )


class ArcConsistencyTests(unittest.TestCase):
    """Judge propagation results from the definition of arc consistency."""

    def test_unsatisfiable_models_can_be_arc_consistent(self) -> None:
        for factory in (problems.triangle2, problems.k4_3color):
            with self.subTest(model=factory.__name__):
                model = factory()
                self.assertTrue(checker.arc_consistent(model))
                self.assertEqual(checker.brute_force_count(model), 0)

    def test_detects_a_value_without_support(self) -> None:
        chain = csp.CSP(
            ["a", "b", "c"],
            {"a": {0, 1}, "b": {0, 1}, "c": {0}},
            {"a": {"b"}, "b": {"a", "c"}, "c": {"b"}},
        )
        self.assertFalse(checker.arc_consistent(chain))
        # One pass over the arcs fixes b but leaves a=1 without support.
        partial = {"a": {0, 1}, "b": {1}, "c": {0}}
        self.assertFalse(checker.arc_consistent(chain, partial))
        closed = {"a": {0}, "b": {1}, "c": {0}}
        self.assertTrue(checker.arc_consistent(chain, closed))
        self.assertFalse(
            checker.arc_consistent(chain, {"a": {0}, "b": set(), "c": {0}})
        )

    def test_confirms_the_closure_computed_by_the_solver(self) -> None:
        models = [
            *_small_models(),
            ("sudoku_easy_1", problems.sudoku("easy", index=0)),
            ("sudoku_hard_1", problems.sudoku("hard", index=0)),
            ("nqueens_8", problems.nqueens(8)),
        ]
        for name, model in models:
            with self.subTest(model=name):
                closure = solver.ac3(model)
                self.assertEqual(
                    closure.consistent, all(closure.domains.values())
                )
                if closure.consistent:
                    self.assertTrue(
                        checker.arc_consistent(model, closure.domains)
                    )
                else:
                    self.assertEqual(checker.brute_force_count(model), 0)


class IndependenceTests(unittest.TestCase):
    """The checker must not depend on the code it judges."""

    def test_source_never_references_the_solver(self) -> None:
        tree = ast.parse(_CHECKER.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute):
                self.assertNotIn(node.attr, ("consistent", "backtrack", "ac3"))
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                self.assertEqual(node.level, 0, "relative import")
                modules = [node.module]
            else:
                continue
            for module in modules:
                self.assertNotEqual(module.split(".")[0], "csp", module)

    def test_module_level_imports_are_standard_library_only(self) -> None:
        tree = ast.parse(_CHECKER.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                modules = [node.module]
            else:
                continue
            for module in modules:
                self.assertIn(module.split(".")[0], sys.stdlib_module_names)

    def test_no_layer_calls_the_solver_or_the_consistency_method(self) -> None:
        model = problems.australia()
        with (
            mock.patch.object(csp.CSP, "consistent", autospec=True) as method,
            mock.patch.object(solver, "backtrack") as search,
            mock.patch.object(solver, "ac3") as propagate,
            mock.patch.object(solver, "_Search") as state,
            mock.patch.object(solver, "_ac3") as queue,
        ):
            self.assertTrue(checker.verify(model, _AUSTRALIA))
            self.assertEqual(checker.brute_force_count(model), 18)
            self.assertTrue(checker.arc_consistent(model))
            self.assertEqual(checker.arc_closure(model), model.domains)
            for backend in checker.available_backends():
                self.assertEqual(checker.external_count(model, backend), 18)
            for spy in (method, search, propagate, state, queue):
                spy.assert_not_called()

    def test_runs_in_a_process_where_the_csp_package_cannot_load(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                [sys.executable, "-I", "-c", _STANDALONE, str(_CHECKER)],
                capture_output=True,
                text=True,
                check=False,
                cwd=directory,
            )
        self.assertEqual(result.stdout.strip(), "independent", result.stderr)
        self.assertEqual(result.returncode, 0)


class SolverAgreementTests(unittest.TestCase):
    """Judge the shared solver with the independent layers."""

    def test_first_solution_of_every_configuration_verifies(self) -> None:
        models = [
            ("nqueens_8", problems.nqueens(8)),
            ("nqueens_12", problems.nqueens(12)),
            ("usa48", problems.usa48()),
            *_small_models(),
        ]
        for name, model in models:
            for label, config in solver.CONFIGS.items():
                with self.subTest(model=name, config=label):
                    result = solver.backtrack(model, **config)
                    self.assertTrue(result.complete)
                    if result.solved:
                        self.assertEqual(
                            checker.violations(model, result.solution), []
                        )
                    else:
                        self.assertIsNone(result.solution)
                        self.assertFalse(checker.verify(model, result.solution))

    def test_solution_counts_match_exhaustive_enumeration(self) -> None:
        for name, model in _small_models():
            expected = checker.brute_force_count(model)
            for label, config in solver.CONFIGS.items():
                with self.subTest(model=name, config=label):
                    result = solver.backtrack(model, count_all=True, **config)
                    self.assertTrue(result.complete)
                    self.assertEqual(result.solution_count, expected)
                    self.assertEqual(result.solved, expected > 0)

    def test_eight_queens_has_92_solutions_by_enumeration(self) -> None:
        model = problems.nqueens(8)
        self.assertEqual(checker.search_space(model), 8**8)
        self.assertEqual(checker.brute_force_count(model), _QUEENS_COUNTS[8])
        for label, config in solver.CONFIGS.items():
            with self.subTest(config=label):
                result = solver.backtrack(model, count_all=True, **config)
                self.assertEqual(result.solution_count, 92)


class ExternalSolverTests(unittest.TestCase):
    """Layer 3: third-party solvers on the same instances."""

    def backends(self) -> list[str]:
        """Return the installed backends, or skip when there is none."""
        found = checker.available_backends()
        if not found:
            self.skipTest("Optional external solvers are not installed")
        return found

    def test_solution_sets_equal_exhaustive_enumeration(self) -> None:
        for backend in self.backends():
            for name, model in _small_models():
                with self.subTest(backend=backend, model=name):
                    expected = list(checker.brute_force_solutions(model))
                    found = checker.external_solutions(model, backend)
                    self.assertCountEqual(found, expected)
                    self.assertEqual(
                        checker.external_count(model, backend), len(expected)
                    )
                    first = checker.external_solve(model, backend)
                    self.assertEqual(first is None, not expected)
                    self.assertEqual(
                        first is None, not checker.verify(model, first)
                    )

    def test_eight_queens_and_larger_instances(self) -> None:
        for backend in self.backends():
            with self.subTest(backend=backend):
                queens = problems.nqueens(8)
                found = checker.external_solutions(queens, backend)
                self.assertEqual(len(found), _QUEENS_COUNTS[8])
                self.assertTrue(all(checker.verify(queens, s) for s in found))
                usa = problems.usa48()
                self.assertTrue(
                    checker.verify(usa, checker.external_solve(usa, backend))
                )

    def test_limit_stops_early_and_shows_uniqueness(self) -> None:
        for backend in self.backends():
            with self.subTest(backend=backend):
                queens = problems.nqueens(8)
                some = checker.external_solutions(queens, backend, limit=5)
                self.assertEqual(len(some), 5)
                self.assertTrue(all(checker.verify(queens, s) for s in some))
                sudoku = problems.sudoku("easy", index=0)
                unique = checker.external_solutions(sudoku, backend, limit=2)
                self.assertEqual(len(unique), 1)
                self.assertEqual(
                    "".join(str(unique[0][v]) for v in sudoku.variables),
                    _SUDOKU_EASY_1,
                )

    def test_agrees_with_the_solver_on_satisfiability(self) -> None:
        for backend in self.backends():
            for name, model in _small_models():
                with self.subTest(backend=backend, model=name):
                    ours = solver.backtrack(model, **solver.CONFIGS["C5"])
                    theirs = checker.external_solve(model, backend)
                    self.assertTrue(ours.complete)
                    self.assertEqual(ours.solved, theirs is not None)

    def test_degenerate_models_and_text_values(self) -> None:
        text = csp.CSP(
            ["a", "b", "c"],
            {name: {"red", "green", 1} for name in "abc"},
            {name: set("abc") - {name} for name in "abc"},
        )
        for backend in self.backends():
            with self.subTest(backend=backend):
                self.assertEqual(
                    checker.external_solutions(csp.CSP([], {}, {}), backend),
                    [{}],
                )
                empty = csp.CSP(["x"], {"x": set()}, {"x": set()})
                self.assertEqual(checker.external_solutions(empty, backend), [])
                self.assertEqual(checker.external_count(text, backend), 6)


class ExternalInterfaceTests(unittest.TestCase):
    """Argument checks that need no external library."""

    def test_rejects_unknown_backend_and_bad_limit(self) -> None:
        model = problems.australia()
        with self.assertRaises(ValueError):
            checker.external_solutions(model, "minizinc")
        with self.assertRaises(ValueError):
            checker.external_solutions(model, "cpsat", limit=0)

    def test_missing_library_is_reported_not_hidden(self) -> None:
        with mock.patch("importlib.util.find_spec", return_value=None):
            self.assertEqual(checker.available_backends(), [])
            for backend in checker.BACKENDS:
                with self.assertRaises(ImportError):
                    checker.external_solve(problems.australia(), backend)

    def test_no_layer_changes_the_model(self) -> None:
        model = problems.sudoku4()
        before = {name: set(values) for name, values in model.domains.items()}
        order = list(model.variables)
        checker.verify(model, solver.backtrack(model).solution)
        checker.brute_force_count(model)
        for backend in checker.available_backends():
            checker.external_solutions(model, backend)
        self.assertEqual(model.domains, before)
        self.assertEqual(model.variables, order)


class ReportingTests(unittest.TestCase):
    """Pin what a violation list says, in which order, for any input."""

    def test_every_reason_with_its_text_and_order(self) -> None:
        found = checker.violations(
            problems.nqueens(4), {"Q0": 0, "Q1": 1, "Q2": 9, "Q4": 0}
        )
        self.assertEqual(
            [str(item) for item in found],
            [
                "Q3 is unassigned",
                "Q4 is not a variable of this problem",
                "Q2=9 is outside its domain",
                "Q0=0 and Q1=1 violate their constraint",
            ],
        )
        self.assertEqual(found[-1].variables, ("Q0", "Q1"))
        self.assertEqual(found[-1].values, (0, 1))

    def test_missing_variables_come_in_declared_order(self) -> None:
        found = checker.violations(problems.australia(), {})
        self.assertEqual(
            [item.variables[0] for item in found],
            ["WA", "NT", "Q", "SA", "NSW", "V", "T"],
        )

    def test_illegal_value_never_reaches_the_predicate(self) -> None:
        # The N-Queens predicate subtracts rows and would raise on text.
        found = checker.violations(
            problems.nqueens(4), {"Q0": "1", "Q1": 3, "Q2": 0, "Q3": 2}
        )
        self.assertEqual(
            [str(item) for item in found], ["Q0='1' is outside its domain"]
        )

    def test_extra_keys_of_any_type_are_unknown(self) -> None:
        for key in (1, None, ("WA",), 2.5):
            with self.subTest(key=key):
                found = checker.violations(
                    problems.australia(), {**_AUSTRALIA, key: 0}
                )
                self.assertEqual([item.kind for item in found], ["unknown"])

    def test_membership_is_equality_and_any_mapping_is_accepted(self) -> None:
        model = csp.CSP(
            ["x", "y"],
            {"x": {1000, "red"}, "y": {1000, "red"}},
            {"x": {"y"}, "y": {"x"}},
        )
        # Values built at run time are equal to the domain's, not identical.
        answer = {"x": int("1000"), "y": "".join(["r", "ed"])}
        self.assertTrue(checker.verify(model, answer))
        frozen = types.MappingProxyType(_AUSTRALIA)
        self.assertTrue(checker.verify(problems.australia(), frozen))


class DirectionTests(unittest.TestCase):
    """Each layer must keep variables, values and edge directions straight."""

    def test_ordering_constraint_in_every_layer(self) -> None:
        model = _ascending()
        only = {"x": 0, "y": 1, "z": 2}
        self.assertTrue(checker.verify(model, only))
        found = checker.violations(model, {"x": 2, "y": 1, "z": 0})
        self.assertEqual([item.values for item in found], [(2, 1), (1, 0)])
        self.assertEqual(list(checker.brute_force_solutions(model)), [only])
        ascending = {"x": {0}, "y": {1}, "z": {2}}
        descending = {"x": {2}, "y": {1}, "z": {0}}
        self.assertTrue(checker.arc_consistent(model, ascending))
        self.assertFalse(checker.arc_consistent(model, descending))
        self.assertEqual(checker.arc_closure(model), ascending)
        for backend in checker.available_backends():
            with self.subTest(backend=backend):
                self.assertEqual(
                    checker.external_solutions(model, backend), [only]
                )

    def test_predicate_that_fails_only_in_the_reverse_call(self) -> None:
        model = types.SimpleNamespace(
            variables=["x", "y"],
            domains={"x": {0, 1}, "y": {0, 1}},
            neighbors={"x": {"y"}, "y": set()},
            constraint=lambda first, a, second, b: first == "y" or a != b,
        )
        self.assertFalse(checker.verify(model, {"x": 0, "y": 0}))
        self.assertEqual(checker.brute_force_count(model), 2)

    def test_edge_listed_only_under_the_later_variable(self) -> None:
        model = types.SimpleNamespace(
            variables=["x", "y"],
            domains={"x": {0, 1}, "y": {0, 1}},
            neighbors={"x": set(), "y": {"x"}},
            constraint=lambda first, a, second, b: a != b,
        )
        self.assertFalse(checker.verify(model, {"x": 0, "y": 0}))
        self.assertEqual(checker.brute_force_count(model), 2)

    def test_arc_consistency_checks_the_later_variable_too(self) -> None:
        pair = csp.CSP(
            ["a", "b"], {"a": {0}, "b": {0, 1}}, {"a": {"b"}, "b": {"a"}}
        )
        self.assertFalse(checker.arc_consistent(pair))
        self.assertTrue(checker.arc_consistent(pair, {"a": {0}, "b": {1}}))
        self.assertEqual(checker.arc_closure(pair), {"a": {0}, "b": {1}})

    def test_canonical_value_order_with_text_and_negative_values(self) -> None:
        model = csp.CSP(
            ["b", "a"],
            {"b": {"z", 10, -3, "A"}, "a": {"b", 2}},
            {"a": set(), "b": set()},
        )
        self.assertEqual(
            [
                (solution["b"], solution["a"])
                for solution in checker.brute_force_solutions(model)
            ],
            [
                (left, right)
                for left in (-3, 10, "A", "z")
                for right in (2, "b")
            ],
        )


class ClosureTests(unittest.TestCase):
    """The definition-based fixpoint that judges AC-3 results."""

    def test_deletes_until_nothing_changes(self) -> None:
        chain = csp.CSP(
            ["a", "b", "c"],
            {"a": {0, 1}, "b": {0, 1}, "c": {0}},
            {"a": {"b"}, "b": {"a", "c"}, "c": {"b"}},
        )
        self.assertEqual(
            checker.arc_closure(chain), {"a": {0}, "b": {1}, "c": {0}}
        )
        self.assertEqual(chain.domains["a"], {0, 1})

    def test_reports_a_wipeout_as_an_empty_domain(self) -> None:
        clash = csp.CSP(
            ["x", "y", "z"],
            {"x": {1}, "y": {1}, "z": {0, 1}},
            {"x": {"y"}, "y": {"x"}, "z": set()},
        )
        self.assertEqual(
            checker.arc_closure(clash), {"x": set(), "y": set(), "z": {0, 1}}
        )
        self.assertFalse(solver.ac3(clash).consistent)

    def test_equals_the_solver_closure_whenever_no_domain_empties(self) -> None:
        models = [
            *_small_models(),
            ("sudoku_easy_1", problems.sudoku("easy", index=0)),
            ("sudoku_hard_1", problems.sudoku("hard", index=0)),
        ]
        for name, model in models:
            with self.subTest(model=name):
                fixpoint = checker.arc_closure(model)
                closure = solver.ac3(model)
                self.assertEqual(closure.consistent, all(fixpoint.values()))
                if closure.consistent:
                    self.assertEqual(closure.domains, fixpoint)
                    self.assertTrue(checker.arc_consistent(model, fixpoint))


class BackendSafetyTests(unittest.TestCase):
    """Layer 3 must run the named library and never return a silent error."""

    def test_repeated_solution_is_an_error(self) -> None:
        model = csp.CSP(["x"], {"x": {0, 1}}, {"x": set()})
        twice = [{"x": 0}, {"x": 0}]
        with (
            mock.patch("importlib.util.find_spec", return_value=object()),
            mock.patch.object(checker, "_cpsat", return_value=twice),
            self.assertRaises(RuntimeError),
        ):
            checker.external_solutions(model, "cpsat")

    def test_each_backend_runs_its_own_library(self) -> None:
        model = problems.australia()
        wrong = AssertionError("the other library was used")
        other = {"cpsat": "_python_constraint", "python-constraint": "_cpsat"}
        for backend in checker.available_backends():
            with (
                self.subTest(backend=backend),
                mock.patch.object(checker, other[backend], side_effect=wrong),
            ):
                self.assertEqual(checker.external_count(model, backend), 18)

    def test_each_backend_needs_only_its_own_package(self) -> None:
        if len(checker.available_backends()) < 2:
            self.skipTest("Needs both optional external solvers")
        real = importlib.util.find_spec
        model = problems.australia()
        for missing, works, fails in (
            ("ortools", "python-constraint", "cpsat"),
            ("constraint", "cpsat", "python-constraint"),
        ):

            def find(name, *args, hidden=missing):
                return None if name == hidden else real(name, *args)

            with (
                self.subTest(missing=missing),
                mock.patch("importlib.util.find_spec", side_effect=find),
            ):
                self.assertEqual(checker.available_backends(), [works])
                with self.assertRaises(ImportError):
                    checker.external_solve(model, fails)
                self.assertTrue(
                    checker.verify(model, checker.external_solve(model, works))
                )

    def test_count_honours_the_limit(self) -> None:
        for backend in checker.available_backends():
            with self.subTest(backend=backend):
                self.assertEqual(
                    checker.external_count(
                        problems.australia(), backend, limit=2
                    ),
                    2,
                )

    def test_edge_without_any_compatible_pair(self) -> None:
        model = csp.CSP(
            ["x", "y", "z"],
            {"x": {1}, "y": {1}, "z": {0, 1}},
            {"x": {"y"}, "y": {"x"}, "z": set()},
        )
        self.assertEqual(checker.brute_force_count(model), 0)
        for backend in checker.available_backends():
            with self.subTest(backend=backend):
                self.assertEqual(checker.external_solutions(model, backend), [])

    def test_cpsat_without_a_proof_is_an_error(self) -> None:
        if "cpsat" not in checker.available_backends():
            self.skipTest("Optional OR-Tools is not installed")
        # pylint: disable-next=import-outside-toplevel
        from ortools.sat.python import cp_model

        for status in (cp_model.UNKNOWN, cp_model.FEASIBLE):
            with (
                self.subTest(status=status),
                mock.patch.object(
                    cp_model.CpSolver, "solve", return_value=status
                ),
                self.assertRaises(RuntimeError),
            ):
                checker.external_solutions(problems.australia(), "cpsat")


if __name__ == "__main__":
    unittest.main()
