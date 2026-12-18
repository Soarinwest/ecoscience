# ADR 0003: Validation results, statuses, outcomes and exit codes

- **Status:** Accepted (decision D4 in ECO-P1-001). The section "Human review and
  unresolved conditions in Phase 2" is **Proposed**: it describes intended behaviour
  that has not been implemented or approved in detail.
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
  prints a message on stderr and nothing on stdout.
- **No success outcome is named VALID** or anything similar.
- **An empty registry is `NO_PACKAGES`.** It exits 0, but the output says that
  nothing was validated.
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
