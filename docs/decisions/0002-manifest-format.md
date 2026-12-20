# ADR 0002: Manifest format, restricted YAML subset, IDs and paths

- **Status:** Accepted (format: decision D2 in ECO-P1-001). The implementation details
  below were decided within the approved scope and are flagged for architectural review.
  Amended on 2026-12-19 by the addendum below (ECO-P1-002), which corrects the statement
  about diagnostics.
- **Date recorded:** 2026-12-18

## Decision

Method packages are directories under a registry root, each holding a `method.yaml`
manifest. Manifests are YAML restricted to a JSON-compatible subset and validated
against JSON Schema Draft 2020-12. The registry is file-based: no database.

### Schema location and versions

- The schemas are `src/ecoscience/schemas/*.schema.json`. That is their only copy.
  They ship inside the package (setuptools `package-data`) and are loaded with
  `importlib.resources`, so editable installs, wheels and any working directory
  resolve them the same way. A test builds a wheel and runs the CLI from it, outside
  the repository. *Change from the Phase 0 proposal, which had a top-level `schemas/`.*
- The three versions are kept distinct:
  - **Manifest schema version:** the `schema_version` field (integer, currently 1).
  - **Method version:** the `version` field (SemVer string).
  - **Software version:** the ecoscience distribution version, reported as
    `ecoscience_version` in results.
- Schema version 1 requires only `schema_version`, `id`, `version`, `title` and
  `review_state`. `documents`, `related_methods`, `checks` and `reviews` are
  optional. Unknown fields are rejected at every object level.
- The schema checks structure only. Cross-field and filesystem rules are registry
  checks:
  - unique IDs
  - reference resolution
  - safe paths
  - review/version consistency

  The registry checks are listed in the README.

### Restricted YAML subset (`src/ecoscience/safe_yaml.py`)

PyYAML only tokenizes and parses; it never constructs objects. EcoScience builds
values from the parser events itself.

**Always rejected:**
- repeated keys
- anchors and aliases (and therefore merge keys)
- every explicit tag
- `%YAML`/`%TAG` directives
- multiple documents
- non-string or complex keys
- empty plain values
- nesting deeper than 20 levels
- files over 256 KiB or not valid UTF-8 (a UTF-8 byte-order mark is accepted)

**Plain (unquoted) scalars:**
- `true`, `false` and `null` (lowercase) map to their JSON values.
- `-?(0|[1-9][0-9]*)` is an integer.
- A JSON-style decimal or exponent is a float, provided it is finite and has no
  trailing fractional zeros. `1.0` is accepted; `1.10` is rejected because it would
  be read as 1.1.
- YAML 1.1 boolean and null words are rejected: `yes`, `No`, `ON`, `off`, `y`,
  `N`, `True`, `~`, `NULL`, and so on.
- Any other plain scalar that starts like a number is rejected: `0012`, `1.0.0`,
  `2026-12-18`, `0x1F`, `1_000`, `1:20`, `+1`, `.5`, `.inf`, `3rd-visit`.
- Everything else is a string.

Quoted and block scalars are always strings. Examples and fixtures quote
identifiers, versions and dates. Diagnostics give the line and column with a short
problem description; they never quote the file's content. *(Not accurate for the Phase 1
code; superseded by the addendum of 2026-12-19.)*

### Method ID convention

IDs are lowercase and namespaced, for example
`forest-inventory.remeasurement-pairing`:
- two or more `.`-separated segments;
- each segment uses ASCII `a-z`, `0-9` and single hyphens, and starts with a letter;
- at most 128 characters;
- Windows device names (`con`, `prn`, `aux`, `nul`, `com0`–`com9`, `lpt0`–`lpt9`)
  are not allowed as segments.

Lowercase-only IDs avoid collisions on case-insensitive filesystems. A logical ID
names a method; ID plus version names a release. Phase 1 allows one package per ID
per registry root (ADR 0005). Package directory names are not required to match
IDs.

### References

- **`related_methods`:** method IDs that must match exactly one schema-valid
  package in the same registry root. Self-references and ambiguous (duplicated)
  targets fail.
- **`checks`:** `{id, requirement}` entries whose IDs must appear in the
  core-controlled allowlist `registry.METHOD_CHECK_IDS`. **That allowlist is empty
  in Phase 1**: no scientific checks are implemented, so every check reference is
  reported as unresolved. A reference never makes code executable.

### Paths referenced by a manifest

These are `documents/*` and `reviews/*/evidence`. Each must be a `/`-separated path
relative to the package directory, naming an existing regular file inside it, with
exact letter case.

**Rejected:**
- backslashes
- absolute paths, including `//server/...`
- any `:` (drive letters, drive-relative paths, alternate data streams, URLs)
- empty, `.` or `..` segments
- segments ending in `.` or a space
- Windows-reserved characters and device names
- control characters
- any component that is a symbolic link, junction or other path-redirecting
  reparse point

The resolved path must stay inside both the package directory and the registry
root. Referenced files are checked for existence only; they are never opened.

### Discovery

The registry root is walked without following links. Every directory holding
`method.yaml` is a package. The following are blocking findings:
- links anywhere under the root
- packages nested inside packages
- manifests with a non-canonical name (`Method.yaml`, `method.yml`)

Unreadable directories make discovery INCONCLUSIVE.

## Deferred

- Generated skill bundles.
- CSL-YAML bibliographies (`references.yaml`) and citation linking.
- Method fields for data requirements, assumptions and estimands (Phase 2, as an
  additive schema change).
- Platform adapters.

## Known limitations

- Hard links to files outside a package cannot be detected reliably.
- jsonschema evaluates `pattern` with Python's `re`; patterns are written to behave
  the same under ECMA-262. `$` is guarded with `(?!\n)` because Python's `$` also
  matches before a final newline.
- The 256 KiB, 20-level and 50-evidence-item limits were chosen as generous bounds,
  not derived from measurements.

## Addendum, 2026-12-19 (ECO-P1-002): what output shows

This addendum supersedes the sentence above saying that diagnostics "never quote the
file's content". That was not true of the Phase 1 code (task T6 in
[project state](../STATE.md)). The corrections were authorized by Soren by sending the
ECO-P1-002 brief, which ChatGPT wrote. This section records the rule that is now
implemented and tested.

**Loader messages** (`safe_yaml`) give the line and column wherever PyYAML reports a
position, including for characters it does not accept, and describe the problem in fixed
words. They do not quote values, keys, tags or anchors. PyYAML's own wording is kept only
where it is fixed text, made of letters, spaces and commas, PyYAML's token names (such as
`<stream end>`) and single quoted YAML indicator characters (such as `':'` or `']'`).
That covers its context phrases, with their position (for example "while scanning a
simple key at line 4, column 1"), and problem phrases such as "mapping values are not
allowed here" or "could not find expected ':'". A problem phrase that quotes a character,
tag handle or anchor from the file is dropped, but a quoted character that is a YAML
indicator can be repeated. A message may also give the line where a repeated key was first
defined, the byte offset of invalid UTF-8, or the file size and its limit. A few messages
have no position: the size limit, an empty file, and an escape sequence or number that
PyYAML cannot convert.

**Schema messages** locate the problem as a path of schema field names and array indices.
They describe it with words and values from the schema: the expected type, the allowed
values and field descriptions. Unknown fields are counted, not named; the message lists
the fields allowed at that place instead.

**Shown by design:**
- paths relative to the registry root: package directories, and the entries that discovery
  reports (links, nested packages, misnamed manifests, entries that could not be read);
- from schema-valid manifests: method IDs, versions, review states, titles (in JSON package
  summaries only), related-method and check IDs, and, for review records, their index,
  kind, method version and date;
- for a referenced document, the field that names it (for example `documents/methodology`)
  and the problem, but not the path written in the manifest;
- exception class names, never their messages.

**Never shown:** command-line values (the `--root` path, unknown options and values),
exception messages, unknown keys, values that break the YAML rules, tag text, path values
written in manifests, and reviewer names.

**Escaping.** Text output escapes non-printable characters as `\uXXXX` on every line,
including those that come from directory names. JSON output is ASCII-only.

**Limits.** This limits what output repeats. It does not make output confidential.
Directory and file names under the registry root, and the identifiers listed above, can
still reveal information. Review output before sharing it.
