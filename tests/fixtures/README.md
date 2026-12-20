# Test fixtures

Everything under this directory is **synthetic test data**. No fixture is a
scientific method, contains scientific content, or has been reviewed. Any
review record found here is fabricated test input that exists only to
exercise structural checks, and is labelled as such.

- `registries/valid/`: two structurally valid packages (`fixture.alpha`,
  `fixture.beta`). Expected outcome: `NO_BLOCKING_FINDINGS`, exit 0.
- `registries/invalid-mixed/`: one valid package next to packages with
  specific defects. Expected outcome: `BLOCKED`, exit 1. The expected
  findings are written out by hand in `tests/test_registry.py`.
- `registries/code-marker/`: a valid package containing Python files that
  would create a marker file if anything imported or ran them. Two steps in
  `tests/test_registry.py` use it:
  - **Non-execution test.** The test copies the package to a temporary
    directory and validates that copy. It asserts that no marker appears and
    that nothing from the copy was imported.
  - **Positive control.** The same test makes a second copy and runs that
    copy's `implementations/run_me.py` directly (`python -I`). It asserts that
    the marker does appear, which shows that the marker mechanism works.

  The registry never runs either file. Neither step executes
  `implementations/__init__.py`.

Most negative cases (paths, YAML pitfalls, links and junctions) are built in
temporary directories by the tests themselves. That keeps each input next to
its expected result, and links can't be stored portably in Git anyway.

Pytest does not collect anything from this directory (`norecursedirs`).
