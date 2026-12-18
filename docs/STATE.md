# Project state

A lightweight record of where the project stands. It is not a source of scientific
specifications. Last updated 2026-12-18.

## Roadmap

| Phase | Scope | State |
| --- | --- | --- |
| 0 | Repository and architecture assessment | Done. Its handoff preceded the approval of ECO-P1-001; there is no separate review record in this repository. |
| 1 | Minimal foundation: registry, schemas, CLI, tests, ADRs (ECO-P1-001) | Implemented; handoff **provisionally accepted for scoping** (see Phase 1 close-out) |
| 2 | First scientific vertical slice: `forest-inventory.remeasurement-pairing` | Scoping only: a specification draft was written (ECO-P2-000) and is **awaiting review**. It stays out of the public repository until it is reviewed. Not approved, not implemented. |
| 3 | Packaging, discovery, Agent Skills adapter, human-facing docs | Not started |
| 4 | Additional methods, reference benchmarks, AI evaluations | Not started |
| 5 | Optional: MCP, R, Quarto site, provenance export, CI, course material | Not started |

Each phase starts only after explicit approval.

## Approved task briefs

- **ECO-P1-001 (Phase 1 foundation).** Approved by Soren on 2026-12-18 on
  ChatGPT's recommendation.
  - **Authorized:** project files under `ecoscience/`; a project-local Python 3.13
    venv; a one-time PyPI install of PyYAML, jsonschema, pytest, setuptools and
    their dependencies.
  - **Not authorized:** Git writes, commits, publication, external data, or later
    phases.
  - **Decisions:** D1–D4, recorded in ADRs 0001–0005.
- **ECO-P2-000 (Phase 2 scoping, documentation only).** Authorized by Soren on
  2026-12-18; the brief was written by ChatGPT.
  - **Authorized:** the method specification and updates to this file.
  - **Not authorized:** code, schema, test or environment changes; dependencies;
    network use; Git writes; an executable method package; implementing Phase 2.
  - **Also recorded:** the Phase 1 decisions and the proposal below.

## Phase 1 close-out

- **Status.** The ECO-P1-001 handoff is provisionally accepted **for scoping**
  (Soren, 2026-12-18, in ECO-P2-000). This accepts it as a basis for planning
  Phase 2. It is not a code review or a scientific review.
- **Reported, not independently verified.** The implementing agent produced and
  reported the results in the evidence table below. No reviewer's independent
  re-run is recorded.
- **Disclosed during Phase 1:**
  - pip's self-version check contacted pypi.org during `pip list` and `pip freeze`,
    outside the approved one-time install. A venv-local `pip.ini` now disables the
    check.
  - pytest first wrote temporary files to the user temp directory. The three
    directories this suite created there were removed. Temporary output now goes to
    the ignored `.tmp/pytest`.
  - Pygments 2.21.0 came in as a dependency of pytest 9.2.0. The approval did not
    predict it.
  - The test network guard blocks only in-process outbound `connect()` calls and
    Python-level `getaddrinfo` lookups. Other in-process socket use and all
    subprocesses (wheel build, module entry point) are not blocked. Full isolation
    is not claimed.
  - `METHOD_CHECK_IDS` is empty. The positive path for a registered check reference
    is shown only with a test-time monkeypatch; no real scientific check exists yet.
- **Found by inspection during ECO-P2-000.** These are Phase 1 documentation and
  exit-path defects. They are recorded here and were not fixed, because this task
  allows no code or ADR changes (tasks T6, T7 and T8):
  - ADR 0002 says diagnostics "never quote the file's content". In fact:
    - the YAML loader quotes the offending text for an ambiguous plain value, a
      duplicate key or an explicit tag (sanitized and truncated), and for a
      trailing-zero number (not sanitized, but only number characters);
    - PyYAML's syntax-error text is passed through unsanitized and can quote input
      characters or tag handles;
    - the schema diagnostic helper names unknown keys (sanitized) and can pass on
      jsonschema messages that embed values.
  - Other output paths can carry input text (task T8). ERROR evidence includes the
    exception message (sanitized), and argparse's usage errors repeat the arguments
    unsanitized. The loader also keeps no line or column positions after loading.
  - The README describes the network guard as blocking "in-process network calls",
    which is broader than what it blocks.
  - Four exit paths differ from decision 3 below (see there).

## Decisions and a proposal recorded on 2026-12-18

Decided by Soren and relayed in ECO-P2-000, except where an item says it is a
proposal. The ADRs are unchanged; if a decision or an approved proposal changes
recorded behaviour, a later task updates them.

1. **Python.** The target remains Python >=3.11. Verification covers Windows CPython
   3.13.15 only. Tasks T1–T3 below are tracked, not attempted.
2. **Schema location.** Keep the single packaged location `src/ecoscience/schemas/`
   with resource-based lookup ([ADR 0002](decisions/0002-manifest-format.md)).
3. **Status and exit mapping.**
   - The decision:
     - an access failure that prevents inspection is INCONCLUSIVE, outcome
       UNRESOLVED, exit 4;
     - an explicitly named root that does not exist is an invocation error, exit 2;
     - a missing required referenced document is a FAIL, exit 1;
     - an unexpected execution fault is ERROR, exit 3.
   - The code matches it in these cases:
     - unreadable directories during discovery (tested);
     - manifests whose status can be read but which cannot be opened (untested);
     - missing roots and documents;
     - faults inside the checks.
   - **Known exceptions, found by inspection (task T7).** The behaviour of pathlib's
     predicates (`is_dir()`, `is_file()`) on a status error was read in the Python
     3.13.15 standard library. There they return False for the errors pathlib
     ignores (ENOENT, ENOTDIR, EBADF and ELOOP, and Windows errors 21, 123 and 1921).
     They re-raise any other error, such as PermissionError. Other versions were not
     checked.
     - A root whose status cannot be read because of a re-raised error gives a
       traceback and exit 1 on 3.13.15. An ignored error, for example a drive that is
       not ready, is reported as not existing, with exit 2.
     - A manifest or referenced file whose status cannot be read gives ERROR on
       3.13.15 for a re-raised error, or FAIL ("not a regular file") for an ignored
       one. It never gives INCONCLUSIVE.
     - An unreadable directory on a referenced path is reported as FAIL rather than
       INCONCLUSIVE.
     - An exception during rendering or writing the output is uncaught and exits 1.
4. **Empty registry.**
   - `list` keeps `NO_PACKAGES` with exit 0 (decision).
   - `validate-packages`: **a proposal, not a decision.** An existing, readable
     registry with no packages would give `NO_PACKAGES` with exit 4, because nothing
     was validated. Until the proposal is approved and implemented (T4), the code,
     ADR 0003 and the README give exit 0, as ADR 0003 specifies.
   - **Impact, by inspection:**
     - The result schema already allows `NO_PACKAGES` and exit 4. Only its
       `exit_code` description needs a change.
     - `results.decide()` does not know the command and returns 0 for
       `NO_PACKAGES`, so it needs the command, or an equivalent flag.
     - Mixed-outcome precedence (3 > 1 > 4 > 0) is preserved, because the
       `NO_PACKAGES` branch is reached only after ERROR, mandatory FAIL and
       mandatory INCONCLUSIVE or NOT_RUN are ruled out.
     - Exit 4 would mean "unresolved, or nothing validated". ADR 0003 would need a
       superseding note or a new ADR.
     - Affected files: `src/ecoscience/results.py`, `src/ecoscience/cli.py`
       (docstring and text output), the README exit table, ADR 0003, and the
       schema's `exit_code` description.
     - Affected tests: `tests/test_cli.py::test_empty_registry`,
       `tests/test_registry.py::test_empty_root_is_not_presented_as_validated`,
       and the `NO_PACKAGES` case of `tests/test_results.py`.

## Phase 1 follow-up tasks (tracked, not attempted)

| ID | Task | Needs |
| --- | --- | --- |
| T1 | Clean install from `requirements-dev-windows-x86_64.txt` in a fresh venv | Network approval |
| T2 | Run the suite on Python 3.11 with normal certificate verification | A 3.11 pip with working TLS; network approval |
| T3 | Run the three skipped symlink tests | A system that allows symlinks (for example Linux, macOS, or Windows with the privilege) |
| T4 | If the proposal is approved: exit 4 for `validate-packages` on an empty registry (decision 4) | Soren's approval of the proposal, then a code task: code, ADR note, README, docstring, schema description, tests |
| T5 | Add the missing tests listed under "Test gaps" | A code task |
| T6 | Correct the Phase 1 documentation: ADR 0002's statement about diagnostics (a superseding note), and the README's network-guard wording | A documentation task |
| T7 | Fix the four exit-path exceptions under decision 3, with tests. Classify each path with one `os.stat` call and explicit error classes instead of pathlib's boolean predicates, and test each case. | A code task |
| T8 | Stop Phase 1 output from echoing input: ERROR evidence carries the exception message, and argparse's usage errors repeat the arguments unsanitized. Replace both with fixed text (plus the sanitized path where an invocation error needs it), with tests. | A code task |

## Test gaps (confirmed by inspection, 2026-12-18)

- **Machine-readable errors.**
  - CLI JSON is schema-validated for `validate-packages` at exits 0, 1, 3 (a check
    ERROR) and 4, for an empty registry, and for `list` on a valid registry.
  - Not covered: `list --format json` on an invalid or an empty registry, or at
    exits 3 and 4.
  - Usage errors (exit 2) and errors raised inside `validate_registry` outside the
    checks (exit 3) write only to stderr. The tests assert empty stdout; no
    machine-readable form exists, by design (ADR 0003).
- **Mixed exit precedence.**
  - Unit tests of `decide()` cover 1 > 4 and 3 > 1 > 4, each with a single
    requirement level.
  - Integration tests cover 3 > 4 (ERROR with NOT_RUN downstream) and 1 > 4 (the
    invalid-mixed registry: FAIL with NOT_RUN).
  - Not covered by integration tests: an ERROR together with a real mandatory FAIL
    (3 > 1), and a mandatory INCONCLUSIVE together with a FAIL.
  - Not covered at all: `decide()` with advisory and mandatory results together, for
    example an advisory FAIL with a mandatory INCONCLUSIVE.
- **Advisory results.** The text output's "WARNING (advisory FAIL)" label is never
  exercised.
- **Unreadable manifest.** The INCONCLUSIVE path for a manifest that cannot be read
  has no test.
- **Registered check reference.** The positive path is covered only by
  `test_registered_check_reference_resolves`, which monkeypatches
  `METHOD_CHECK_IDS`. With an empty allowlist, no real scientific check can show it.

## Phase 2 specification (draft, not published)

A draft specification for `forest-inventory.remeasurement-pairing` v0.1 was written
in ECO-P2-000. It is a draft for review: not approved and not implemented. It stays
out of the public repository until it has been reviewed. The method stays DRAFT, and
no review is recorded.

## Open questions

1. **Phase 2 approval.** Approve, amend or reject the draft specification, and the
   scope of ECO-P2-001.
2. **Scientific questions.** The open questions listed in the draft specification.
3. **Empty registry.** Approve or reject the `validate-packages` proposal (decision
   4).
4. **Machine-readable invocation errors.** Should exit 2, and exit 3 outside the
   checks, also emit a JSON envelope? Today both write to stderr only.
5. **License.** None has been selected.

## Known limitations and defects

- No scientific methods, checks, analysis contracts or run records exist yet. The
  Phase 2 draft specification is a document only, and it is not published yet.
  `registry.METHOD_CHECK_IDS` is empty, so any manifest `checks` reference fails.
- **Empty registry:** `validate-packages` exits 0, as ADR 0003 specifies. A change to
  exit 4 is proposed (decision 4), not approved or implemented.
- **Exit paths:** four exceptions to decision 3 (T7).
- **Diagnostics quote file content**, contrary to ADR 0002 (T6). Most quoting is
  sanitized and truncated; PyYAML's syntax-error text is not.
- **Python 3.11 is unverified** (T2). Only Windows 11 x86-64 with CPython 3.13.15 has
  been tested.
- **Symlink tests are skipped on this machine:** the account lacks the symlink
  privilege. Junction tests cover Windows links. The symlink cases are expected to
  run on Linux or macOS but have not been run there (T3).
- **Hard links** to files outside a package are not detected.
- **The network guard** in the test suite blocks only in-process outbound
  `connect()` calls and Python-level `getaddrinfo` lookups; it is not process
  isolation. Subprocess tests (wheel build, module entry point) rely on `--no-index`
  and on not needing the network.
- **Installing from the requirements record** has been checked against the
  existing environment offline, but not in a clean environment (T1).
- **No license** has been selected.

## Test and verification evidence

| Date | Command (project root, PowerShell) | Result |
| --- | --- | --- |
| 2026-12-18 | `.\.venv\Scripts\python.exe -m pytest -q -rs -p no:cacheprovider` | 203 passed, 3 skipped (symlink privilege unavailable), 0 failed; CPython 3.13.15, Windows 11 x86-64 |
| 2026-12-18 | Same suite run with the user profile directory as cwd | 203 passed, 3 skipped |
| 2026-12-18 | `.\.venv\Scripts\python.exe -m pip check` | No broken requirements |
| 2026-12-18 | The first command again, after the ECO-P2-000 documentation changes and the pre-publication clean-up (a source comment, `.gitignore`, `.gitattributes`, the README and this file) | 203 passed, 3 skipped (symlink privilege unavailable), 0 failed |
