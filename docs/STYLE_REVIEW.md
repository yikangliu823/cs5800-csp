# Independent code review

The review followed the [Google Python Style Guide](https://google.github.io/styleguide/pyguide.html)
and checked the implementation separately from the original authoring pass.
It covered structure, imports, names, type annotations, public docstrings,
exception boundaries, resource cleanup and test readability.

## Measured checks on source revision de85582

- Full standard-library test suite: 27 tests passed.
- Ruff 0.17.6: lint and formatting checks passed for all 11 Python files.
- Pylint 4.1.4 with Astroid 4.3.4: passed using Google's configuration, without
  command-line rule overrides.
- Thirty baseline reference records: unchanged, including two fresh processes
  with different Python hash seeds.
- Independent finite-table corpus: 600 solver comparisons and 100 AC-3 checks
  passed.
- A real spawned worker that ignored normal termination was forcibly reaped;
  no child process remained after the test.

## Reproduce the style checks

```sh
python -m pip install -r requirements-dev.txt
ruff check csp tests
ruff format --check csp tests
```

For the reviewed Pylint check, use version 4.1.4 and Google's
[pinned configuration](https://raw.githubusercontent.com/google/styleguide/8bdadbb0732b387aaa26f553dd9033484d1a2071/pylintrc):

```sh
pylint --rcfile=/path/to/downloaded/pylintrc csp tests
```

Configuration SHA-256:
`6e7c72c556651e961fa3e393c231970acdeb73d9894c9587c5e0bc4a8c46b643`.

Three narrow source-level exceptions are documented: the subprocess boundary
reports arbitrary worker errors to its supervisor, and two plotting imports are
intentionally deferred so the core has no mandatory plotting dependency.
The automated checks support the human-readable review; they do not constitute
endorsement or certification by Google. Future changes must preserve the contract
and pass the same tests and continuous style checks.

## Rendering follow-up

After the measured run, a separate plot-only revision corrected category margins
and label spacing and added distinct line styles. The new plotting regression
passed; all 84 panel-label bounding boxes were checked at the 160-dpi export
resolution. The independent reviewer reran Ruff and Google-configured Pylint
successfully across all 12 Python files. The optional plotting test has one
additional deferred-import exception; production exceptions remain unchanged.
The solver and recorded trial data were not modified.

The final full local suite, including the rendering regression, passed all 28
tests. Continuous integration separately exercises the dependency-free core and
the optional plotting test.
