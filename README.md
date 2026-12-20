# EcoScience

**A Python framework for documenting and checking ecological research methods, designed for scientists and AI assistants.**

A research team asks whether tree regeneration has declined over the last decade. An analyst joins two forest inventories, calculates the change in seedling density, and produces a convincing figure. Then someone asks whether both surveys counted seedlings of the same size.

Every number in the figure could be reproducible while the comparison remains unresolved.

EcoScience aims to bring the field protocol, analytical assumptions, and checks that matter for a comparison into one place. Researchers should be able to see which observations entered an estimate, what evidence supports the method, and where they still need a field scientist's judgment. An AI assistant should be able to use the same evidence and explain what it actually checked.

> [!IMPORTANT]
> **Pre-alpha.** The current code discovers method packages and checks their structure. The repository contains synthetic test packages only. The first ecological method, forest inventory remeasurement pairing, is a draft awaiting review. EcoScience cannot yet validate field data or run a scientific analysis.

[Try the registry](#quick-start) · [Explore the forest example](#three-visits-to-one-forest-plot) · [Read the technical reference](#technical-reference) · [See the roadmap](#roadmap)

## Why EcoScience?

Much of the information needed to interpret environmental data lives outside the dataset. A field manual defines an eligible tree. A data steward knows when plot boundaries changed. An analyst remembers why a station was excluded from a trend. Those decisions are easy to lose when a project changes hands or an AI assistant works from a table and a short prompt.

Even a familiar question like *Has regeneration declined?* can lead to two different analyses.

| Research question | Evidence needed |
| --- | --- |
| How did seedling density change on plots measured in both periods? | Stable plot identities, comparable measurements, and a record of which visits were retained or excluded |
| How did average seedling density change across all forest land in the region? | Evidence that the sampling design, coverage, and estimator support inference to that population |

The first analysis can describe the matched plots. A regional claim needs additional support. EcoScience is designed to help people recognize that distinction before they choose a method or interpret a result.

## Quick start

You can explore the registry without field data, an AI account, or an API key. Run the following commands from the repository root in Windows PowerShell.

The project has been tested on Windows 11 x86-64 with CPython 3.13.15. Python 3.11 is the declared minimum. Compatibility with 3.11 and other operating systems remains unverified.

### Set up a local environment

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --no-cache-dir --only-binary=:all: PyYAML jsonschema pytest setuptools
.\.venv\Scripts\python.exe -m pip install --no-cache-dir --no-index --no-build-isolation --no-deps -e .
```

The first installation downloads dependencies. The second installs EcoScience from your working copy. The [Windows dependency record](requirements-dev-windows-x86_64.txt) lists the versions used during development. A clean installation from those pins still needs verification. See the [Python environment decision](docs/decisions/0004-python-environment.md).

### Explore the synthetic packages

List the packages in the example registry.

```powershell
.\.venv\Scripts\ecoscience.exe list --root tests\fixtures\registries\valid
```

Validate the same packages and request machine-readable results.

```powershell
.\.venv\Scripts\python.exe -m ecoscience validate-packages --root tests\fixtures\registries\valid --format json
```

The expected outcome is `NO_BLOCKING_FINDINGS` with exit code `0`. This means the packages satisfied the structural checks that ran. Scientific review is a separate process.

Now try a registry containing deliberately flawed packages.

```powershell
.\.venv\Scripts\ecoscience.exe validate-packages --root tests\fixtures\registries\invalid-mixed
```

Expect `BLOCKED` and exit code `1`. The text report summarizes checks and highlights problems or items requiring human review. To see every package, including the passing package named `good`, run the following command.

```powershell
.\.venv\Scripts\ecoscience.exe list --root tests\fixtures\registries\invalid-mixed
```

The row for `good` reads `no blocking findings`. `list` still exits `1` for this registry, because other packages in it have blocking findings.

> [!TIP]
> Keep `--root` in these examples. The default is a `methods` directory in the current working directory. The repository has no such directory yet.

## Three visits to one forest plot

This synthetic example illustrates the proposed first method, `forest-inventory.remeasurement-pairing`. It describes expected scientific reasoning for a future implementation.

A monitoring program compares consecutive observed visits to the same plot. Its documentation supports comparing visits A and B. A revised field protocol took effect before visit C.

| Visit | Measurement date | Protocol | Interval from previous visit | Evidence for comparison |
| --- | --- | --- | ---: | --- |
| A | 2019-03-01 | V1 | — | First observation |
| B | 2020-03-01 | V1 | 366 days | A–B supported by field documentation |
| C | 2021-03-01 | V2 | 365 days | B–C unresolved pending review of V2 |

**Three visits produce two candidate intervals.** B belongs to both. Counting the four interval endpoints as independent visits would inflate the sample count. Dropping B and comparing A with C would silently change the pairing rule.

A useful response from a researcher or an AI assistant would make the next decision clear.

> We can describe the change from A to B. Before including B–C, check whether the revised protocol changed the sampled area or the minimum seedling size. Until we resolve that question, report B–C separately as an unresolved comparison.

Software can calculate the intervals and trace which visits contributed to each pair. The field protocol and a qualified reviewer establish whether the change affects the measurement. The same case can teach a student, test an implementation, and evaluate whether an AI assistant recognizes when to ask for evidence.

## How the framework is designed to work

The core unit is a **versioned scientific method package**. Each package should bring together the scientific question, data requirements, assumptions, protocol-specific guidance, checks, worked examples, references, and review history.

A general method can serve multiple monitoring programs. For example, several projects might use the same slope estimator while applying different rules for how many observations a station needs to enter a trend analysis. Keeping those rules explicit helps researchers identify which decisions transfer to a new dataset.

The planned workflow follows five steps.

1. **Define the question.** Record the target quantity, population, sampling units, and intended comparison in a short analysis contract.
2. **Select a method.** Identify applicable versions, supporting sources, alternatives, and assumptions that still need evidence.
3. **Inspect the observations.** Check identifiers, units, timing, eligibility, and missing data. Preserve original records and explain exclusions.
4. **Resolve findings.** Separate automated checks from questions requiring human judgment. Explain which results remain useful and which conclusions must wait.
5. **Record the analysis.** Preserve input and method versions, parameters, evidence, uncertainty, and decisions in readable and machine-readable reports.

### Working with AI assistants

The registry is designed to support a shared scientific reference for people and models. Planned integrations will let an assistant retrieve relevant methods on demand, run trusted local checks, and return evidence a researcher can inspect.

An assistant with documentation alone should identify which checks it recommends. An assistant that runs a check should identify the method version, show the result, and disclose anything it could not evaluate. Both should limit their conclusions to the observations and population the evidence supports.

### Measuring whether the framework helps

The research goal is to determine whether structured guidance and executable checks help people and models catch consequential mistakes while accepting sound analyses. Planned evaluations will compare performance on the same tasks with different levels of access to literature, method packages, and tools.

Measures will include method selection, numerical accuracy, missed errors, false alarms, appropriate requests for more evidence, and reproducibility. Public teaching cases will include worked answers. Separate held-out cases will test whether the lessons transfer to unfamiliar problems.

## Technical reference

The registry reads `method.yaml` manifests from disk. It checks package structure and references without executing code supplied by a package.

| Registry check | What it examines |
| --- | --- |
| `registry.discovery` | Directory access, links, nested packages, and misnamed manifests |
| `package.manifest-load` | Regular file, size limit, and restricted YAML syntax |
| `package.manifest-schema` | Conformance with the [method schema](src/ecoscience/schemas/method.schema.json) |
| `package.unique-id` | Each method ID may occur in only one package within a registry root, regardless of version. |
| `package.paths` | Referenced files exist within the package and satisfy path rules |
| `package.references` | Related methods resolve uniquely and referenced checks are registered |
| `package.review-state` | Technical and scientific review claims include a record for the declared version |

All current registry checks are mandatory. No scientific check IDs are registered yet. A review record still requires human verification. When a prerequisite fails, dependent checks appear as `NOT_RUN` with a reason.

### Example manifest

This illustrative manifest uses schema version 1. The referenced Markdown file must exist alongside the manifest.

```yaml
schema_version: 1
id: "forest-inventory.example-method"
version: "0.1.0"
title: "Illustrative forest inventory method"
review_state: "DRAFT"
documents:
  methodology: "methodology.md"
related_methods: []
checks: []
reviews: []
```

Quote identifiers, versions, and ambiguous strings. The restricted YAML subset rejects repeated keys, anchors, aliases, tags, and ambiguous unquoted values such as `yes`, `0012`, and `1.10`. See the [manifest format decision](docs/decisions/0002-manifest-format.md).

### Reading results

Both commands support `--format text` and `--format json`. Text is the default. JSON results go to standard output and follow the [validation result schema](src/ecoscience/schemas/validation-result.schema.json). Diagnostics go to standard error.

| Check status | Interpretation |
| --- | --- |
| `PASS` | The specified criterion was met. |
| `FAIL` | Evidence shows that the criterion was violated. |
| `INCONCLUSIVE` | Available evidence cannot settle the question. |
| `NOT_APPLICABLE` | The check does not apply for a recorded reason. |
| `NOT_RUN` | The check could not start or was skipped for a recorded reason. |
| `ERROR` | The check failed to execute or returned an unusable result. |

| Exit code | Current CLI behavior |
| ---: | --- |
| 0 | No blocking findings. For `list`, also a registry root that contains no packages (outcome `NO_PACKAGES`) |
| 1 | A mandatory requirement failed, for example a missing referenced document |
| 2 | Invocation error: bad arguments, or a `--root` that does not exist, is not a directory, or is not a valid path. Nothing is written to standard output |
| 3 | A check or internal operation failed to execute correctly, or the report could not be produced or written. Do not use any partial output |
| 4 | A mandatory requirement remains unresolved, for example a directory or file that could not be read. For `validate-packages`, also a registry root that contains no packages (outcome `NO_PACKAGES`), because nothing was validated |

For a valid invocation, precedence is `3 > 1 > 4 > 0`. **Check the outcome as well as the exit code.** Exit code `4` with outcome `NO_PACKAGES` means the registry root was readable but held no packages. Exit code `4` with outcome `UNRESOLVED` means that something could not be checked. Inside the registry root, a path that does not exist is a finding (`FAIL`). If a directory cannot be listed, a path cannot be inspected, or the manifest cannot be opened, the check is `INCONCLUSIVE`, unless the same check also found a violation; then it is `FAIL` and lists both. Referenced documents are checked for existence only and never opened, so a document that exists but cannot be read still passes. On Windows, a `--root` whose path is too long for the Windows API, or that is on a network share that dropped out, is reported as not existing (exit 2), not as unreadable (exit 4). See the [result status decision](docs/decisions/0003-result-statuses.md) and [project state](docs/STATE.md).

### Running the tests

```powershell
.\.venv\Scripts\python.exe -m pytest
```

The tests use synthetic fixtures and are designed to run offline. The test guard blocks selected connection and name-resolution calls in the test process. It does not isolate subprocesses. Symbolic-link tests may be skipped on Windows when the account lacks the required privilege.

## Roadmap

| Stage | Scope |
| --- | --- |
| Available | Local package discovery, manifest validation, text and JSON results |
| Draft awaiting review | Forest inventory remeasurement pairing, including visit accounting and protocol changes |
| Planned | Analysis contracts, data checks, run records, teaching examples, and portable AI context bundles |
| Further research | Independent benchmarks and methods for trends, community ecology, spatial analysis, and remote sensing |
| Possible extensions | Agent Skills, Model Context Protocol, R, Quarto, and course materials |

Explore the [Python package](src/ecoscience/), [synthetic fixtures](tests/fixtures/), [architecture decisions](docs/decisions/), and [development record](docs/STATE.md).

## Contributing scientific examples

A useful first contribution is a small synthetic example of a mistake you have encountered. Describe the research question, why the result looked plausible, what revealed the error, and how you established the expected answer. Include a valid comparison case so a proposed check has to distinguish between the two.

Developers can test whether the software implements a documented rule. Domain reviewers can assess whether the rule applies to the stated protocol and whether the interpretation follows from the evidence. Both reviews should identify the version examined.

**Protect research data.** Use synthetic examples in public discussions. Keep restricted plot locations, credentials, and unpublished records in authorized environments. Reports deliberately show paths relative to the registry root and, from schema-valid manifests, method IDs, versions, titles, review states, related-method and check IDs, and the position, kind, version, and date of review records. Apart from these, diagnostics locate problems by field name, line, and column instead of quoting the manifest, and they do not repeat command-line values or exception messages. This limits what output repeats, but it does not make output confidential: directory and file names still appear. Review output before sharing it with collaborators or external AI services. See the [manifest format decision](docs/decisions/0002-manifest-format.md) for the full list.

## License

The project owner has not selected a license. No permission to redistribute is currently granted.
