# EcoScience

An open, model-independent framework for documenting, selecting, executing and
validating ecological and environmental analysis methods. It is meant to be used
by people directly or through AI agents, without depending on any AI model.

## Status: pre-alpha (Phase 1 foundation)

- **No scientific methods exist yet.** There is no `methods/` directory. The only
  packages in this repository are synthetic test fixtures under `tests/fixtures/`.
- **What works today:** a file-based method registry that discovers method
  packages, loads their manifests safely, checks them against a JSON Schema, checks
  IDs, references, paths and review claims, and reports the results as text or
  JSON.
- **What it does not do:** run analyses, validate data, review science, or certify
  anything. A package with *no blocking findings* conforms to the package contract
  as checked. That is **not** a scientific review and **not** evidence that a method
  is scientifically valid.

| Capability | State |
| --- | --- |
| Package registry and structural validation (`list`, `validate-packages`) | Implemented and tested |
| Scientific method packages | None yet; first one proposed for Phase 2 |
| Analysis contracts, data checks, run records | Proposed (Phase 2) |
| Agent Skills, MCP, R, Quarto docs, CI | Later phases; not started |
| Scientific review of anything | None has occurred |

## Setup (Windows, PowerShell)

Verified on Windows 11 x86-64 with python.org CPython 3.13.15. Python 3.11 is the
declared minimum but has **not** been verified. Other platforms are unverified. See
[ADR 0004](docs/decisions/0004-python-environment.md).

Always call the project's own interpreter. Never use bare `pip` or `pytest`, which
may belong to a different Python.

Commands run to create the current environment:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --no-cache-dir --only-binary=:all: PyYAML jsonschema pytest setuptools
.\.venv\Scripts\python.exe -m pip install --no-cache-dir --no-index --no-build-isolation --no-deps -e .
```

The exact versions installed are recorded in
[`requirements-dev-windows-x86_64.txt`](requirements-dev-windows-x86_64.txt), which
is a platform-specific record, not a cross-platform lock. Installing from that file
(`... pip install --no-cache-dir --only-binary=:all: -r requirements-dev-windows-x86_64.txt`)
has been checked against the existing environment offline, but **not** yet in a
clean environment.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Tests run offline. An autouse fixture blocks in-process network calls as a
regression guard; it does not isolate subprocesses. Symbolic-link tests are skipped
where the account cannot create symlinks (the default on Windows without Developer
Mode); junction tests cover links on Windows.

## Usage

```powershell
.\.venv\Scripts\ecoscience.exe list --root tests\fixtures\registries\valid
.\.venv\Scripts\ecoscience.exe validate-packages --root tests\fixtures\registries\invalid-mixed
.\.venv\Scripts\python.exe -m ecoscience validate-packages --root tests\fixtures\registries\valid --format json
```

- `--root DIR`: registry root (default `methods` in the current directory).
- `--format text|json`: output format (default `text`). JSON goes to stdout only and
  follows `src/ecoscience/schemas/validation-result.schema.json`. Diagnostics go to
  stderr.

| Exit | Meaning |
| --- | --- |
| 0 | No blocking findings within the checked scope (outcome `NO_BLOCKING_FINDINGS`), or no packages found (`NO_PACKAGES`: nothing was validated) |
| 1 | A mandatory requirement failed: invalid package (`BLOCKED`) |
| 2 | Usage or invocation error, such as bad arguments or a missing or non-directory `--root`. No checks run and nothing goes to stdout. |
| 3 | A check failed to execute, or an internal error occurred (`BLOCKED`). A defect in ecoscience. |
| 4 | A mandatory requirement is unresolved (`UNRESOLVED`), for example an unreadable directory |

Precedence when several apply: 3 > 1 > 4 > 0. Statuses are `PASS`, `FAIL`,
`INCONCLUSIVE`, `NOT_APPLICABLE`, `NOT_RUN` and `ERROR`; see
[ADR 0003](docs/decisions/0003-result-statuses.md).

### Package checks (all mandatory)

| Check | What it establishes |
| --- | --- |
| `registry.discovery` | The root was walked without following links, with no links, nested packages, misnamed manifests or unreadable directories |
| `package.manifest-load` | `method.yaml` is a regular file within the size limit and valid under the restricted YAML subset |
| `package.manifest-schema` | The manifest conforms to method schema version 1 |
| `package.unique-id` | No other package in the root declares the same method ID, whatever its version |
| `package.paths` | Referenced files are safe relative paths that exist inside the package |
| `package.references` | Related methods resolve to exactly one package, and check IDs are registered in the core. No scientific checks are registered yet, so any check reference fails. |
| `package.review-state` | TECHNICALLY_TESTED and SCIENTIFICALLY_REVIEWED claims have a review record for the current version. Software cannot confirm that a review happened, so a passing claim is flagged for human review. |

If an earlier check does not pass, the checks that depend on it are reported as
`NOT_RUN` with the reason. They are never omitted.

## Method package manifest (schema version 1)

```yaml
schema_version: 1
id: "forest-inventory.example-method"   # lowercase, namespaced; quote it
version: "0.1.0"                         # Semantic Versioning; quote it
title: "Human-readable title"
review_state: "DRAFT"                    # DRAFT | TECHNICALLY_TESTED | SCIENTIFICALLY_REVIEWED | DEPRECATED
documents:                               # optional; '/'-separated paths inside the package
  methodology: "methodology.md"
related_methods: []                      # optional; IDs in the same registry root
checks: []                               # optional; {id, requirement: mandatory|advisory}
reviews: []                              # optional; {kind, reviewer, date, method_version, evidence}
```

This example shows the format only; it is not a real method. Manifests use a
restricted YAML subset: no anchors, aliases, tags or repeated keys, and ambiguous
unquoted values such as `yes`, `0012` or `1.10` are rejected rather than
reinterpreted. Details: [ADR 0002](docs/decisions/0002-manifest-format.md).

## Repository layout

```text
src/ecoscience/       core package: safe_yaml, registry, results, cli
src/ecoscience/schemas/  method and validation-result JSON Schemas (only copy)
tests/                pytest suite; tests/fixtures/ holds synthetic packages
docs/decisions/       architecture decision records (ADRs)
docs/STATE.md         roadmap, open questions, known limitations, test evidence
```

## License

No license has been selected yet. Until the project owner chooses one, no license is
granted. Do not redistribute.
