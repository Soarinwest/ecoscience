# ADR 0003: Validation results, statuses, outcomes and exit codes

- **Status:** Accepted (decision D4 in ECO-P1-001). The section "Human review and
  unresolved conditions in Phase 2" is **Proposed**: it describes intended behaviour
  that has not been implemented or approved in detail. Amended on 2026-12-19 by the
  addendum at the end (ECO-P1-002): empty registries, filesystem errors and output
  failures.
- **Date recorded:** 2026-12-18

## Decision

### Closed status set

| Status | Meaning |
| --- | --- |
| `PASS` | The check completed and its criterion was met. |
| `FAIL` | The check completed and its criterion was not met. |
| `INCONCLUSIVE` | The evidence is insufficient or does not establish the condition. |
| `NOT_APPLICABLE` | Justified inapplicability; a rationale is required. |
| `NOT_RUN` | Not performed (for example, a prerequisite did not pass); a rationale is required. |
| `ERROR` | The check failed to execute or produced an invalid result. Never reported as PASS. |

There is no `WARNING` status. Requirement (`mandatory` or `advisory`) is a separate
field. The text output shows an advisory FAIL as `WARNING (advisory FAIL)`, but the
stored status stays `FAIL`. Every result carries a non-empty rationale.

### Policy (`results.decide`)

| Condition (first match wins) | Outcome | Exit |
| --- | --- | --- |
| Any `ERROR`, mandatory or advisory | `BLOCKED` | 3 |
| Any mandatory `FAIL` | `BLOCKED` | 1 |
| Any mandatory `INCONCLUSIVE` or `NOT_RUN` | `UNRESOLVED` | 4 |
| No packages found (and none of the above) | `NO_PACKAGES` | 0 |
| Otherwise | `NO_BLOCKING_FINDINGS` | 0 |

*The `NO_PACKAGES` row is superseded for `validate-packages` by the addendum of
2026-12-19.*

- **Precedence:** 3 > 1 > 4 > 0.
- **ERROR blocks even for advisory checks**, pending a future policy review.
- **Exit 2 is reserved for usage and invocation errors:** bad arguments, or a
  missing or non-directory `--root`. These are handled before any check runs, and
  produce a message on stderr and nothing on stdout.
- **Invalid packages exit 1, not 3.** Schema, parse, path and reference failures
  are invalid-package findings (FAIL).
- **Exit 3 means a defect in ecoscience.** It covers a check that raises or
  returns an invalid result, which becomes ERROR with the remaining checks still
  reported. It also covers an unexpected exception outside the checks, which
  prints a message on stderr and nothing on stdout. *(Amended 2026-12-19: exit 3 also
  covers output that could not be produced or written. A write failure, such as a closed
  pipe, need not be a defect, and standard output may then hold partial output that must
  not be used. See the addendum.)*
- **No success outcome is named VALID** or anything similar.
- **An empty registry is `NO_PACKAGES`.** It exits 0, but the output says that
  nothing was validated. *(Superseded for `validate-packages`, which now exits 4: see the
  addendum of 2026-12-19.)*
- **The structural package checks are mandatory in Phase 1.** No advisory checks
  exist yet.

### JSON envelope

The envelope is defined by `src/ecoscience/schemas/validation-result.schema.json`
(format version 1). It contains:
- `format`, `format_version`, `ecoscience_version` and `command`;
- a `scope` statement;
- `outcome` and `exit_code`;
- per-package summaries;
- per-status counts;
- results.

Each result records:
- `check_id` and `check_version`;
- `phase` (`package-validation`);
- `subject`: kind, path relative to the root, and method ID once the manifest is
  schema-valid;
- `status` and `requirement`;
- `rationale`, `evidence` (concise, sanitized, at most 50 items) and `remediation`;
- `requires_human_review`.

The output has no timestamps or absolute paths, so identical input files give
identical output. **This is not a scientific run record**; run manifests come in
Phase 2.

### Human review in Phase 1

`requires_human_review` is true when a package's TECHNICALLY_TESTED or
SCIENTIFICALLY_REVIEWED claim passes structurally. Software can confirm that a
matching review record exists, but not that the review took place or was adequate.

## Human review and unresolved conditions in Phase 2 (Proposed)

- **Mandatory unresolved vs failure.**
  - FAIL means the evidence shows the requirement is violated. Example: duplicate
    plot-visit keys.
  - INCONCLUSIVE means the evidence needed to decide is absent or insufficient.
    Example: design metadata missing from an analysis contract.
  - A mandatory INCONCLUSIVE gives `UNRESOLVED` (exit 4), so it can never pass
    silently and is never conflated with a demonstrated failure.
- **Human acknowledgement** will be recorded as a separate, explicit record:
  - who (identity or role);
  - when;
  - which result (check ID, version and subject);
  - the reason.

  It never changes a result's status: an acknowledged FAIL is still FAIL.
- **An override**, if ever allowed, will need a defined policy naming the check
  and phase, a reason, and a reviewer identity or role. It changes the policy
  outcome, not the status, and it appears in every report.

## Addendum, 2026-12-19 (ECO-P1-002): empty registries, filesystem errors, output failures

Soren authorized these changes by sending the ECO-P1-002 brief, which ChatGPT wrote. They
approve proposal 4 ("empty registry") and carry out decision 3 ("status and exit
mapping"), both recorded in [project state](../STATE.md). Everything else in this record
stands.

### Empty registry

An existing, readable registry root that contains no packages gives the outcome
`NO_PACKAGES` for both commands. `list` exits 0, because it listed everything there is.
`validate-packages` exits 4, because nothing was validated. No result is added to the
report for this. It holds the passing discovery result only, and the text output says
that nothing was validated. `results.decide()` now takes the command.

| Condition (first match wins) | Outcome | Exit |
| --- | --- | --- |
| Any `ERROR`, mandatory or advisory | `BLOCKED` | 3 |
| Any mandatory `FAIL` | `BLOCKED` | 1 |
| Any mandatory `INCONCLUSIVE` or `NOT_RUN` | `UNRESOLVED` | 4 |
| No packages found, `list` | `NO_PACKAGES` | 0 |
| No packages found, `validate-packages` | `NO_PACKAGES` | 4 |
| Otherwise | `NO_BLOCKING_FINDINGS` | 0 |

The precedence 3 > 1 > 4 > 0 is unchanged. A root that cannot be read is `UNRESOLVED`,
not `NO_PACKAGES`. The JSON envelope keeps format version 1; only its descriptions
changed.

### Missing paths versus access failures

Filesystem errors are classified explicitly, with directory listings and `os.stat` or
`os.lstat` calls, instead of with pathlib's boolean predicates. On CPython 3.13.15 those
predicates return False for some errors and raise others.

- **Registry root (`--root`).** These are invocation errors (exit 2, nothing on stdout):
  - a root that does not exist (`FileNotFoundError` or `NotADirectoryError`), including an
    empty value, which is not taken to mean the current directory;
  - one that is not a valid path (an embedded NUL character, or Windows error 123);
  - an existing root that is not a directory.

  Any other error is an access failure. The run goes on, and discovery reports the root as
  unreadable (`INCONCLUSIVE`, exit 4) in a normal report. Known limitation: the root is
  judged by the error class alone, so on Windows an existing root whose path is too long
  for the Windows API, or that is on a network share that dropped out, is reported as not
  existing (exit 2) instead of unreadable (exit 4).
- **Inside the root, absence is decided by listings.** A path is missing (`FAIL`) only
  when a listing of the directory that should hold it lacks its name. An error from
  inspecting a path that was listed is an access failure (`INCONCLUSIVE`), whatever its
  class. On Windows, `FileNotFoundError` also comes from a path too long for the Windows
  API and from a network share that dropped out, so it does not show that a listed path is
  absent. A path that disappears between the listing that found it and its inspection is
  treated the same way. Each check lists the directories it needs again, so a referenced
  document that is already gone when `package.paths` lists its directory is missing
  (`FAIL`), even if discovery saw it. Repeat a run during which files may have changed.
- **Discovery.** A directory or entry that cannot be read is `INCONCLUSIVE`.
- **Manifest.** A manifest that cannot be inspected or read is `INCONCLUSIVE`, including
  one that disappears after discovery listed it.
- **Referenced documents.** A path that is unsafe, missing or outside the package is
  `FAIL`. A path that cannot be checked because of an access failure is `INCONCLUSIVE`.
  If one package has both kinds, `package.paths` is `FAIL` and lists both. Referenced
  documents are checked for existence only and never opened, so a document that exists but
  cannot be read still passes.
- **Packages that could not be read.** A package that could not be read may declare any
  method ID. While any package or directory could not be read (a discovery entry, or a
  manifest left `INCONCLUSIVE` or `ERROR`), the IDs of schema-valid packages cannot show
  that an ID is absent or unique. A related-method ID that no schema-valid package
  declares, or that exactly one declares, is then `INCONCLUSIVE` instead of `FAIL` or
  passing, and `package.unique-id` is `INCONCLUSIVE` where it would otherwise pass.
  Self-references, ambiguous IDs and duplicates among schema-valid packages stay `FAIL`.
- **Windows errors.** CPython reports "device not ready" (error 21) and sharing violations
  (error 32) as `PermissionError`, so they count as access failures.

The checks for links, junctions and path containment are unchanged.

### Failures outside the checks

- **Producing the report.** An exception while the text or JSON report is produced exits
  3. A message goes to stderr, naming the exception class only, and nothing goes to
  stdout.
- **Writing the report.** If writing to stdout fails, ecoscience does not write to stdout
  again. Standard output is pointed at the null device, so that Python's final flush can
  neither fail again nor change the exit code. A message on stderr says that any output is
  incomplete and must not be used, and the exit code is 3. The same applies to help and
  version text. argparse ignores a failed write, so its writes go through the same check.
  Every write is flushed at once, so a failure is caught whether or not Python buffers
  standard output (`PYTHONUNBUFFERED`, `-u`).
- **Writing a message.** If writing to stderr fails, standard error is pointed at the null
  device in the same way. The message is lost, but the exit code (2 or 3) is kept; without
  this, Python's final flush would fail again and the process would exit 120.
- **Errors raised by a check.** `ERROR` evidence names the exception class, not its
  message, which can contain input or absolute paths.
