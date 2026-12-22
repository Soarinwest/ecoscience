# Project state

A lightweight record of where the project stands. It is not a source of scientific
specifications. Last updated 2026-12-22.

## Roadmap

| Phase | Scope | State |
| --- | --- | --- |
| 0 | Repository and architecture assessment | Done. Its handoff preceded the approval of ECO-P1-001; there is no separate review record in this repository. |
| 1 | Minimal foundation: registry, schemas, CLI, tests, ADRs (ECO-P1-001) | Implemented; handoff **provisionally accepted for scoping** (see Phase 1 close-out). Corrections (ECO-P1-002) implemented on 2026-12-19 and **awaiting review**. |
| 2 | First scientific vertical slice: `forest-inventory.remeasurement-pairing` | A specification draft was written (ECO-P2-000) and amended with a dated change log (ECO-P2-001). It stays out of the public repository until it is reviewed. ECO-P2-001 added an in-memory audit of synthetic data, with tests and an offline example, on 2026-12-21; it is **awaiting review**. ECO-P2-001A (2026-12-22) tightened one regression test and recorded the evidence. The method stays DRAFT and is not registered. The output files and command are not started. |
| 3 | Packaging, discovery, Agent Skills adapter, human-facing docs | Not started |
| 4 | Additional methods, reference benchmarks, AI evaluations | Not started |
| 5 | Optional: MCP, R, Quarto site, provenance export, CI, course material | Not started |

Each phase starts only after explicit approval. Outside the phases, an experimental
forest review pilot lives in `pilots/forest-review/` (see below).

## Approved task briefs

- **ECO-P1-001 (Phase 1 foundation).** Approved by Soren on 2026-12-18.
  - **Authorized:** project files under `ecoscience/`; a project-local Python 3.13
    venv; a one-time PyPI install of PyYAML, jsonschema, pytest, setuptools and
    their dependencies.
  - **Not authorized:** Git writes, commits, publication, external data, or later
    phases.
  - **Decisions:** D1–D4, recorded in ADRs 0001–0005.
- **ECO-P2-000 (Phase 2 scoping, documentation only).** Authorized by Soren on
  2026-12-18.
  - **Authorized:** the method specification and updates to this file.
  - **Not authorized:** code, schema, test or environment changes; dependencies;
    network use; Git writes; an executable method package; implementing Phase 2.
  - **Also recorded:** the Phase 1 decisions and the proposal below.
- **ECO-P1-002 (Phase 1 corrections).** Sent by Soren on
  2026-12-19. The brief states that sending it authorizes the local corrections it
  describes.
  - **Authorized:** tasks T4–T8 with regression tests; the README and fixture README
    wording; ADR addenda; schema descriptions; command help; this file.
  - **Not authorized:** Git writes or attribution, publication, network requests, new
    dependencies, license changes, or Phase 2 implementation. The draft specification
    stays local and unedited.
  - **Also requested:** a review of the draft specification against a list of scientific
    recommendations, returned to Soren separately as proposals.
- **ECO-P2-001 (Phase 2 computational core).** Sent by Soren on 2026-12-21. The brief
  states that sending it authorizes the local work it describes.
  - **Authorized:** amending the private draft specification with a dated change log,
    keeping the original privately; an in-memory audit function with a packaged
    contract schema and tests; a minimal offline example; this file.
  - **Not authorized:** Git writes, publication, new dependencies, network or external
    services, real data, changes to exclusions or the license, registering the method,
    or the output and command work.
  - **Not conferred:** scientific review, or validation of any real monitoring program.
- **ECO-AG-001 (forest review pilot).** Sent by Soren on 2026-12-21.
  - **Authorized:** a local pilot under `pilots/forest-review/` with invented cases,
    reviewer profiles, deterministic checks, scripted test doubles and tests.
  - **Not authorized:** network or model calls, external agents, installations,
    private data, Git writes, attribution, deployment or license changes.
  - **Not conferred:** the profiles describe areas of inquiry. They confer no
    credentials, are not peer review and speak for no agency, industry or stakeholder.
- **ECO-AG-001A (pilot corrections).** Sent by Soren on 2026-12-22. Sending it
  authorized the narrow schema exception described under the pilot, corrections to
  response collection and count checks, and the explicit pilot schema list in
  `tests/test_packaging.py`. ADR 0001 and the project instructions are unchanged.
- **ECO-P2-001A (pairing verification).** Sent by Soren on 2026-12-22. It approves the
  two follow-ups proposed in the ECO-AG-001A handoff.
  - **Authorized:** the refused-purpose test in `tests/test_pairing.py`; evidence and
    outstanding items in this file; two decision notes returned to Soren privately.
  - **Not authorized:** production or specification changes, Git writes,
    installations, external agents, publication, changes to exclusions or the
    license, or ECO-P2-002. The method stays DRAFT.
- **ECO-AG-002 (first live forest review trial).** Sent by Soren on 2026-12-22. It
  covers preparing and processing a manual trial of the pilot under
  `pilots/forest-review/runs/` (git-ignored), with no changes to source, profiles,
  cases, tests or evaluation files. Soren operates the reviewer sessions.
- **Commit.** On 2026-12-22 Soren asked for the work so far to be committed: ECO-P2-001
  and ECO-P2-001A, the pilot (ECO-AG-001 and ECO-AG-001A), and the earlier
  documentation edits.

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
- **Found by inspection during ECO-P2-000.** Unless a bullet says otherwise, these
  are Phase 1 documentation and exit-path defects. They are recorded here and were
  not fixed by this task, because it allows no code or ADR changes (tasks T6, T7 and
  T8):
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
    unsanitized.
  - The loader keeps no line or column positions after loading, so a later check
    cannot report a line and column. This is a limitation, not a defect, and no task
    tracks it yet.
  - The README described the network guard as blocking "in-process network calls",
    which is broader than what it blocks. It has since been corrected by the README
    rewrite of 2026-12-18.
  - The README committed as `c0b8e8e` has two wording defects, outside this task,
    which changes only the specification and this file. Its `package.unique-id` row
    says "One active package per method ID", but the code has no notion of an active
    package: it allows one package per method ID in a registry root, whatever the
    version. It also says `validate-packages` "should also report the package that
    passed", but its text output shows only results that are not PASS or
    NOT_APPLICABLE, or that need human review, so the passing package of that example
    is not named. `list` and the JSON output show every package. No task tracked these
    when this list was written; ECO-P1-002 fixed them (see below).
  - Four exit paths differ from decision 3 below (see there).
- **Corrected by ECO-P1-002 (2026-12-19), awaiting review.** These defects from the list
  above are fixed, with tests:
  - the diagnostics that quoted file content (T6, with an addendum to ADR 0002);
  - the output that echoed input (T8);
  - the two README wording defects;
  - the four exit-path exceptions (T7).

  The loader still keeps no positions after loading, so later checks still cannot report
  a line and column.
- **Found by the adversarial review of ECO-P1-002 and fixed in the same task (2026-12-19),
  awaiting review.** Each has a regression test:
  - When standard error also failed, Python's final flush failed again and the process
    exited 120. The same happened for help and version text written to a failed
    standard output. A failed stream is now pointed at the null device, and the exit code
    (2 or 3) is kept.
  - A path that a directory listing showed, but whose status raised `FileNotFoundError`, was
    reported as missing (`FAIL`). On Windows that error also comes from a path too long for
    the Windows API. It is now an access failure (`INCONCLUSIVE`).
  - A related-method ID declared only by a package that could not be read was a `FAIL`
    (exit 1), and `package.unique-id` could pass falsely. Both are now `INCONCLUSIVE`
    while any package could not be read. This predates ECO-P1-002.
  - Two kinds of malformed manifest made PyYAML raise a plain `ValueError`, which was
    reported as an ecoscience defect (exit 3). They are now `FAIL`. This predates
    ECO-P1-002.
  - YAML syntax messages had lost PyYAML's fixed wording, such as "could not find expected
    ':'". It is kept again, with the position of the construct it names. Characters that
    PyYAML does not accept are now located by line and column.
  - The README and ADR 0003 overstated what an unreadable referenced document gives, and
    the README omitted related-method and check IDs from what output shows.
- **Found by a second adversarial review of ECO-P1-002 and fixed in the same task
  (2026-12-19), awaiting review.** Each has a regression test:
  - With unbuffered standard output (`PYTHONUNBUFFERED=1` or `python -u`), help or version
    text that could not be written still exited 0 with no message, because argparse
    ignores a failed write. argparse's writes are now checked like the report's. The
    closed-pipe tests run in both modes.
  - With no standard output at all (as under `pythonw`), usage errors exited 3, not 2.
  - While a package could not be read, a related method declared by exactly one readable
    package still passed. It is now `INCONCLUSIVE`. The messages for these cases said
    "could be read" where only schema-valid packages count; they now say "schema-valid".
  - Tests were missing for duplicates among readable packages while another package could
    not be read, for each error class on a referenced directory that was listed, for a
    referenced file that cannot be resolved, and for a crashed schema check.
  - Wording: the README now says that a check with both an access failure and a violation
    is `FAIL`. ADR 0003, the registry docstring and the known limitations now say which
    disappearing paths are access failures. The `--help` exit-code list names the
    invalid-path case.

## Decisions and a proposal recorded on 2026-12-18

Decided by Soren and relayed in ECO-P2-000, except where an item says it is a
proposal. ECO-P1-002 amended ADR 0002 and ADR 0003 with addenda dated 2026-12-19. If a
decision or an approved proposal changes recorded behaviour again, a later task updates
them.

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
   - **Fixed in ECO-P1-002 (T7, 2026-12-19).** Each path is now classified explicitly. The
     root is judged by the class of its `os.stat` error. Inside the root, a path is missing
     only when a directory listing lacks its name, and any error from inspecting a listed
     path is an access failure. A rendering or write failure exits 3. The
     unreadable-manifest path is now tested. See the addendum to
     [ADR 0003](decisions/0003-result-statuses.md).
4. **Empty registry.**
   - `list` keeps `NO_PACKAGES` with exit 0 (decision).
   - `validate-packages`: **a proposal, not a decision.** An existing, readable
     registry with no packages would give `NO_PACKAGES` with exit 4, because nothing
     was validated. Until the proposal is approved and implemented (T4), the code,
     ADR 0003 and the README give exit 0, as ADR 0003 specifies.
   - **Approved and implemented on 2026-12-19.** Soren approved the proposal by sending
     ECO-P1-002. `validate-packages` now gives `NO_PACKAGES` with exit 4, and `list`
     keeps exit 0. The impact list below was the estimate made before the change; the
     changes it names were made.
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

## Phase 1 follow-up tasks

| ID | Task | Needs | State |
| --- | --- | --- | --- |
| T1 | Clean install from `requirements-dev-windows-x86_64.txt` in a fresh venv | Network approval | Open |
| T2 | Run the suite on Python 3.11 with normal certificate verification | A 3.11 pip with working TLS; network approval | Open |
| T3 | Run the three skipped symlink tests | A system that allows symlinks (for example Linux, macOS, or Windows with the privilege) | Open |
| T4 | If the proposal is approved: exit 4 for `validate-packages` on an empty registry (decision 4) | Soren's approval of the proposal, then a code task: code, ADR note, README, docstring, schema description, tests | Done in ECO-P1-002; awaiting review |
| T5 | Add the missing tests listed under "Test gaps" | A code task | Done in ECO-P1-002, except the gaps that remain by design; awaiting review |
| T6 | Correct ADR 0002's statement about diagnostics with a superseding note. (The README's network-guard wording is corrected in the README rewrite of 2026-12-18.) | A documentation task | Done in ECO-P1-002: diagnostics changed and an ADR 0002 addendum added; awaiting review |
| T7 | Fix the four exit-path exceptions under decision 3, with tests. Classify each path with one `os.stat` call and explicit error classes instead of pathlib's boolean predicates, and test each case. | A code task | Done in ECO-P1-002; awaiting review |
| T8 | Stop Phase 1 output from echoing input: ERROR evidence carries the exception message, and argparse's usage errors repeat the arguments unsanitized. Replace both with fixed text (plus the sanitized path where an invocation error needs it), with tests. | A code task | Done in ECO-P1-002, without repeating any `--root` path; awaiting review |

## Test gaps (confirmed by inspection, 2026-12-18)

**Status after ECO-P1-002 (2026-12-19).** The new tests cover:
- `list --format json` on invalid and empty registries, and at exits 3 and 4;
- 3 > 1 and 1 > 4 with real mandatory failures;
- `decide()` with advisory and mandatory results together;
- the advisory warning label, through a report built in the test, because no advisory
  check exists yet;
- the unreadable manifest, with a real access failure on Windows.

The adversarial review of ECO-P1-002 found more gaps, now covered: the review-record
index with more than one record, a root that raises `NotADirectoryError`, a failure while
producing JSON, and a manifest or referenced document that is not a regular file (a FIFO,
simulated). Each of those tests was shown to fail against a deliberately broken copy of
the code.

Still open:
- the positive path for a registered check reference, which waits for real checks in
  Phase 2;
- a machine-readable form for exit 2 and for exit 3 outside the checks, which do not
  exist by design (open question 4).

The list below is the original record.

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
in ECO-P2-000. On 2026-12-21 it was amended under ECO-P2-001 with a dated change log,
and the earlier text is kept privately. It is a draft for review and is not approved.
It stays out of the public repository until it has been reviewed. The method stays
DRAFT, and no review is recorded.

## Phase 2 increment (ECO-P2-001, awaiting review)

- **What exists.** `ecoscience.pairing.audit(contract, visits)` takes the analysis
  contract and the visit CSV as bytes and returns typed results in memory:
  - the 19 checks, with requirements fixed in the code (only `pair-interval-range` is
    advisory);
  - the outcome and exit code, with precedence 3 > 1 > 4 > 0;
  - five ledgers: rows, visit identities, plots and namespaces, edges, and
    determinations;
  - the retained pairs eligible for export, at exit 0 only;
  - three counts: unresolved edges that need a determination still awaiting review
    (V), edges whose only open issue is review, and exploratory edges (E). They are
    not computed at exit 3, or when the row checks never ran.

  Parsing (`parse.py`), decisions (`decide.py`) and reconciliation (`reconcile.py`)
  are separate modules in `src/ecoscience/pairing/`. The contract schema is in
  `src/ecoscience/schemas/`. The function reads no data file and writes no file; it
  loads only its packaged contract schema.
- **Not done.** There is no command, file input, output file, report rendering or run
  record. The method is not registered: `METHOD_CHECK_IDS` stays empty, and `list`
  and `validate-packages` are unchanged.
- **Decisions applied, in brief:**
  - an interval range can only warn, never exclude;
  - each contract names one synthetic measurement, and each comparability
    determination has an explicit scope; overlapping coverage is rejected;
  - a determination can decide an edge only when it is recorded as reviewed or is a
    declared synthetic assumption. A determination awaiting review leaves the edge
    unresolved, unless a rule that comes earlier in the decision order already blocks
    or excludes it;
  - each CSV record must be one physical line;
  - a header name that matches a reserved column only after trimming spaces and
    ignoring case is rejected;
  - reconciliation checks the ledger structure as well as the count identities.
- **Interpretation choices awaiting review.** These include:
  - the name of the new flag `history-uncertain`, for edges of a plot whose visit
    order is unresolved;
  - counting in V the unresolved edges that need an `incompatible` or `same-plot`
    determination awaiting review;
  - keeping whole-file scope for unattributable rows.

  The full list is in the private change log.
- **Shared helper.** `results.blocking_outcome()` was factored out of
  `results.decide()`, so the audit reuses the same precedence. `decide()` behaves as
  before.
- **Example.** `examples/pair_audit_demo.py` runs three synthetic cases (B01, B02 and
  NB20) from inline data. It prints only fixed text, counts, edge ordinals and elapsed
  days.
- **Refused-purpose test (ECO-P2-001A).** The test for B21 now spies on both CSV
  readers: the private instance that `read_visits` uses and the process-wide
  `csv.reader`. It first checks that they are separate objects, so one patch cannot
  hide the other. Each spy records a call before raising, so a call is seen even if
  the audit swallows the error. The test also checks the rejection reason. The spies
  see only calls made through those two names during this test. They cannot see a
  reader bound before the test patches it, `_csv.reader` called directly, or parsing
  by hand.
- **Benchmark coverage.** The test table holds 111 hand-derived inputs (B and NB cases
  and negative controls). These cases from the draft's NB01–NB53 have no test yet:
  - deferred to the output and command work (ECO-P2-002): NB40 and NB45–NB53;
  - deferred to later test work: NB03 (`bridge-and-flag` run), NB04, NB05, NB09–NB11,
    NB13, NB15, NB24, NB25, NB27 (i), NB31 (runs i, ii and iv) and NB34.

  NB33, NB44 and the runs of NB06–NB08 that relied on excluding out-of-range pairs
  were superseded by the decision that an interval range only warns.
- **Open items (ECO-P2-001A).**
  - **CP-6, owner decision.** Should reports also give the exclusion-evidence figures
    in runs that retain pairs? The draft gives them only when nothing is retained. The
    ledgers keep the evidence in every run, and report rendering belongs to ECO-P2-002.
    A decision note was returned privately.
  - **Undeclared namespace.** Reconciliation compares the ledgers with each other but
    never with the contract's declared namespaces. If all five ledgers were rewritten
    consistently to an undeclared namespace after assembly, reconciliation would pass
    and the run would exit 0 with its export eligible. No contract and visit file
    reaches that state: a row with an undeclared namespace is `IDENTITY_INVALID` and
    the run exits 1. This was probed with exact, case, space, full-width and
    zero-width variants and with the 111 test inputs. So this is a limit of the
    post-assembly integrity check, not an input defect. Namespace references are not
    recomputed either. Proposed, not applied: pass the declared namespaces to
    reconciliation, add one structural check and two regression tests.

## Forest review pilot (experimental, outside the phases)

- **What exists.** `pilots/forest-review/` is a local, file-based pilot for one
  question: can independent reviewers with different scientific responsibilities find
  consequential errors that one generalist misses? It prepares reviewer packets from
  invented cases, runs deterministic checks, validates and reconciles responses, and
  scores them against answer keys. Its README is the reference.
- **Separate from the core.** No production code depends on it, and the root test suite
  does not collect its tests. By a narrow exception authorized in ECO-AG-001A for this
  pilot only, its three JSON Schemas and its offline checks live in the pilot folder,
  outside `src/ecoscience/`. `tests/test_packaging.py` lists the three schemas
  explicitly, and the package ships only the core's schemas. The exception ends when
  the pilot is retired, and in any case before any production use.
- **Status.** ECO-AG-001A corrected the ECO-AG-001 pilot: collection no longer depends
  on arrival order, and count checks apply only to the claims that link them. Its
  review accepted the handoff on 2026-12-22 on the reported results, without
  re-running the code. Nothing in the pilot is scientifically validated, and its public
  cases are development cases.
- **Next.** ECO-AG-002 prepares a manual feasibility trial on the main case: one
  generalist, one generalist with all checklists and six specialist sessions, each
  mode under the same ceilings. Its runs stay in the git-ignored `runs/` folder. One
  development case can show feasibility and cost only.

## Open questions

1. **Phase 2 approval.** Approve, amend or reject the draft specification, and the
   scope of ECO-P2-001. *Updated 2026-12-21: ECO-P2-001 amended the draft and added
   the in-memory audit. Open: review of that increment and its interpretation choices,
   and the scope of the output and command work.*
2. **Scientific questions.** The open questions listed in the draft specification.
3. **Empty registry.** Approve or reject the `validate-packages` proposal (decision
   4). *Resolved 2026-12-19: approved and implemented in ECO-P1-002.*
4. **Machine-readable invocation errors.** Should exit 2, and exit 3 outside the
   checks, also emit a JSON envelope? Today both write to stderr only.
5. **License.** None has been selected.
6. **Pairing decisions from ECO-P2-001A.** CP-6, and whether to adopt the proposed
   namespace check in reconciliation (see the Phase 2 increment).

## Known limitations and defects

- No scientific method is registered, and no analysis command, report format or run
  record exists. The in-memory pairing audit (Phase 2 increment above) handles
  synthetic data only, is DRAFT and is not registered. The Phase 2 draft
  specification is not published yet. `registry.METHOD_CHECK_IDS` is empty, so any
  manifest `checks` reference fails.
- **Visible identifiers.** By design, reports show paths relative to the registry root
  and identifiers from schema-valid manifests. The list is in the
  [ADR 0002](decisions/0002-manifest-format.md) addendum. Output is not confidential.
- **Access failures are mostly simulated in tests.** Most Windows and POSIX error cases
  are simulated by replacing `os` functions. Only these real failures are exercised:
  - a Windows sharing violation on a manifest;
  - an invalid Windows path name;
  - closed standard-output and standard-error pipes, with buffered and unbuffered output;
  - a manifest or referenced document deleted during a run.

  The POSIX branch of the unreadable-manifest test (mode 000) has not run. Windows paths
  longer than the Windows API allows were checked by the review agents, not by a test.
- **Filesystem changes during a run** are not handled specially. A path that disappears
  between the listing that found it and its inspection is an access failure
  (`INCONCLUSIVE`, exit 4). A referenced document that is already gone when
  `package.paths` lists its directory is missing (`FAIL`, exit 1), even if discovery saw
  it. Repeat a run during which files may have changed.
- **An unreachable registry root is reported as missing.** `--root` is judged by the error
  class alone, so on Windows an existing root whose path is too long for the Windows API,
  or that is on a network share that dropped out, gives exit 2 instead of an unreadable
  root (exit 4). Deciding absence by listing the parent directory, as inside the root,
  would fix this; it needs care for empty values, missing parents and paths below a file.
- **If standard error also fails** while a failure is being reported, no message is
  shown, but the exit code still reports the failure (tested with closed pipes).
- **Packages that could not be read** make every related-method reference that would
  otherwise pass or be missing, and every `package.unique-id` that would pass,
  `INCONCLUSIVE`, so one unreadable package marks the other packages as having blocking
  findings.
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
| 2026-12-18 | The first command again, at commit `c0b8e8e` (README rewrite), with this file's later ECO-P2-000 changes uncommitted | 203 passed, 3 skipped (symlink privilege unavailable), 0 failed |
| 2026-12-19 | The first command again, after ECO-P1-002 and the fixes from its two review rounds | 310 passed, 3 skipped (symlink privilege unavailable), 0 failed |
| 2026-12-19 | The same suite with `PYTHONUNBUFFERED=1` set (run from Git Bash) | 310 passed, 3 skipped |
| 2026-12-19 | `.\.venv\Scripts\python.exe -m pytest -q`, the command in the README | 310 passed, 3 skipped |
| 2026-12-19 | The four commands under "Explore the synthetic packages" in the README | Exits 0, 0, 1 and 1, as the README states. The `invalid-mixed` validation reports `BLOCKED` with PASS 20, FAIL 7, INCONCLUSIVE 0, NOT_APPLICABLE 13, NOT_RUN 9, ERROR 0. The `good` row of `list` reads "no blocking findings" |
| 2026-12-19 | Mutation check by a scratch script, not in the repository: 13 deliberate defects in the ECO-P1-002 changes, each run against the tests written for it | All 13 detected |
| 2026-12-22 | Previously reported for ECO-P2-001 (handoff of 2026-12-22): a mutation check and a per-case comparison by scratch scripts, not in the repository, and the example run twice | 43 of 43 deliberate defects detected; 111 of 111 test inputs match their hand-derived expectations; the example output repeats. The local logs were re-read on 2026-12-22 and show these counts |
| 2026-12-22 | Previously reported for ECO-AG-001A (handoff of 2026-12-22): pilot tests, packaging checks on isolated copies, and the offline demo run four times in fresh folders | 82 passed; each removed or stray schema copy fails the inventory test; a wheel built from a full copy holds the three core schemas and no pilot file; the demo outputs are byte-identical |
| 2026-12-22 | Fresh, after ECO-P2-001A: `.\.venv\Scripts\python.exe -m pytest "tests/test_pairing.py::test_refused_purpose_never_hashes_or_parses_the_visit_bytes" -v -p no:cacheprovider --basetemp=.tmp\e01` | 1 passed |
| 2026-12-22 | Fresh: `.\.venv\Scripts\python.exe -m pytest tests\test_pairing.py -q -rs -p no:cacheprovider --basetemp=.tmp\e02` | 285 passed, 0 skipped |
| 2026-12-22 | Fresh: `.\.venv\Scripts\python.exe -m pytest -q -rs -p no:cacheprovider --basetemp=.tmp\e03` | 596 passed, 3 skipped (symlink privilege unavailable), 0 failed; CPython 3.13.15, Windows 11 x86-64 |
| 2026-12-22 | Fresh: `.\.venv\Scripts\python.exe -m pytest pilots\forest-review\tests -q -rs -p no:cacheprovider --basetemp=.tmp\e04` | 82 passed, 0 skipped |
| 2026-12-22 | Fresh: `.\.venv\Scripts\python.exe examples\pair_audit_demo.py`, run twice | Exit 0 both times; the two outputs are byte-identical, and identical to the output recorded before the ECO-P2-001 fix round |
| 2026-12-22 | Fresh: reader probes by a scratch script, not in the repository. On disposable copies, a premature read of the visit bytes is inserted into the purpose check and its error swallowed | The revised test fails for the private reader, `csv.reader` and `csv.DictReader`, and when the private instance is replaced by the shared module. The previous version missed all four. Neither version sees a reader bound at import, `_csv.reader` called directly, or parsing by hand |
| 2026-12-22 | Fresh: the mutation check and the per-case comparison re-run after ECO-P2-001A | 43 of 43 detected; 111 of 111 match, with a table identical to the earlier run |
