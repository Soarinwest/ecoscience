"""File-based method registry: discovery, safe loading, schema and reference checks.

Nothing found under a registry root is imported, executed or evaluated.
Manifests are parsed by ecoscience.safe_yaml; other package files are only
checked for safe location and existence, never opened.

Filesystem errors are classified explicitly (docs/decisions/0003-result-statuses.md).
Inside the registry root, a path is missing (FAIL) only when a listing of the directory
that should hold it lacks its name. Any error from inspecting a path is an access failure
that leaves the question open (INCONCLUSIVE). That includes FileNotFoundError for a path
that was listed: Windows raises it for a path too long for its API and for a network share
that dropped out, and a path that disappears between its listing and its inspection is
treated the same way. Each check lists again, so a path gone before that listing is missing.
The CLI rejects a root that does not exist before validation starts; here, a root that cannot be
resolved is reported as unreadable. Diagnostics never repeat exception messages, which can
contain absolute paths.
"""

from __future__ import annotations

import json
import os
import re
import stat
from dataclasses import dataclass, field
from functools import cache
from importlib import resources
from pathlib import Path

import jsonschema

from ecoscience import safe_yaml
from ecoscience.results import CheckResult, Report, Requirement, Status, Subject, cap, safe_text

MANIFEST = "method.yaml"
PHASE = "package-validation"
CHECK_VERSION = "1"

#: Core-controlled allowlist of check IDs that a manifest may reference.
# Empty in Phase 1 because no scientific checks exist yet, so every
# check reference is reported as unresolved. Phase 2 registers real checks here.
METHOD_CHECK_IDS: frozenset[str] = frozenset()

#: Package-validation checks, in execution order. All are mandatory.
CHECKS = {
    "registry.discovery": "Registry root walked without following links; no links, nested or misnamed manifests, or unreadable directories.",
    "package.manifest-load": "method.yaml is a regular file within the size limit and valid under the restricted YAML subset.",
    "package.manifest-schema": "Manifest conforms to method schema version 1.",
    "package.unique-id": "No other package in the registry root declares the same method ID, whatever its version.",
    "package.paths": "Referenced files are safe relative paths that exist inside the package.",
    "package.references": "Related methods resolve to exactly one package; check IDs are registered in the core.",
    "package.review-state": "TECHNICALLY_TESTED / SCIENTIFICALLY_REVIEWED claims have a matching review record for the current version.",
}

_NAME_SURROGATE = 0x20000000  # Windows reparse-tag bit for symlinks, junctions and similar
_RESERVED_NAME = re.compile(r"(con|prn|aux|nul|com[0-9]|lpt[0-9]|conin\$|conout\$)(\..*)?", re.IGNORECASE)
_REVIEW_KIND = {"TECHNICALLY_TESTED": "technical", "SCIENTIFICALLY_REVIEWED": "scientific"}


@dataclass
class Finding:
    status: Status
    rationale: str
    evidence: list[str] = field(default_factory=list)
    remediation: str | None = None
    requires_human_review: bool = False


@dataclass
class _Package:
    rel: str  # POSIX path relative to the registry root ('.' for the root itself)
    dir: Path
    manifest: object = None
    schema_ok: bool = False

    @property
    def manifest_rel(self) -> str:
        return MANIFEST if self.rel == "." else f"{self.rel}/{MANIFEST}"

    @property
    def method_id(self) -> str | None:
        return self.manifest["id"] if self.schema_ok else None


@dataclass
class _Discovery:
    packages: list[_Package] = field(default_factory=list)
    links: list[str] = field(default_factory=list)
    nested: list[str] = field(default_factory=list)
    misnamed: list[str] = field(default_factory=list)
    unreadable: list[str] = field(default_factory=list)


# --- schemas ---------------------------------------------------------------

@cache
def load_schema(name: str) -> dict:
    """Load a bundled schema by name ('method', 'validation-result' or 'remeasurement-pairing-contract')."""
    resource = resources.files("ecoscience") / "schemas" / f"{name}.schema.json"
    return json.loads(resource.read_text(encoding="utf-8"))


@cache
def _validator(name: str):
    cls = jsonschema.Draft202012Validator
    return cls(load_schema(name), format_checker=cls.FORMAT_CHECKER)


def _json_type(value) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    return {int: "integer", float: "number", str: "string", list: "array", dict: "object"}[type(value)]


def _describe(error) -> str:
    """Concise schema diagnostic that does not echo long or unsafe values."""
    where = "/".join(str(p) for p in error.absolute_path) or "(top level)"
    kind, expected = error.validator, error.validator_value
    if kind == "required":
        problem = safe_text(error.message)
    elif kind == "additionalProperties":  # unknown keys are not repeated; the allowed ones are
        allowed = list(error.schema.get("properties", {}))
        unknown = len(set(error.instance) - set(allowed))
        problem = f"{unknown} unknown field(s), not repeated here; allowed: {', '.join(allowed)}"
    elif kind == "type":
        problem = f"expected {expected} but found {_json_type(error.instance)}"
        if expected == "string" and not isinstance(error.instance, (list, dict)):
            problem += "; quote the value"
    elif kind == "enum":
        problem = "must be one of: " + ", ".join(str(v) for v in expected)
    elif kind == "const":
        problem = f"must be {expected!r}"
    elif kind == "pattern":
        problem = "does not match the required format"
    elif kind == "format":
        problem = f"is not a valid {expected}"
    elif kind == "not":
        problem = "contains disallowed characters"
    elif kind in ("minLength", "maxLength"):
        problem = f"length must be {'at least' if kind == 'minLength' else 'at most'} {expected}"
    elif kind == "uniqueItems":
        problem = "contains duplicate entries"
    else:  # jsonschema's own message could embed the value
        problem = f"does not satisfy the schema rule '{kind}'"
    description = error.schema.get("description") if isinstance(error.schema, dict) else None
    if description and kind in ("type", "pattern", "format", "not", "minLength", "maxLength"):
        problem += f" (expected: {description})"
    return f"{where}: {problem}"


# --- filesystem helpers ----------------------------------------------------

def _kind(path: Path) -> str:
    """'link', 'dir', 'file' or 'other' for the path itself, which is never followed.

    'link' covers symbolic links and Windows junctions or other path-redirecting reparse
    points. One os.lstat call. OSError propagates: callers report it as an access failure,
    because the path was listed before it was inspected.
    """
    st = os.lstat(path)
    if stat.S_ISLNK(st.st_mode) or getattr(st, "st_reparse_tag", 0) & _NAME_SURROGATE:
        return "link"
    if stat.S_ISDIR(st.st_mode):
        return "dir"
    return "file" if stat.S_ISREG(st.st_mode) else "other"


def _rel(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def _discover(root: Path) -> _Discovery:
    """Walk the root without following links. Every directory holding method.yaml is a package."""
    found = _Discovery()
    stack: list[tuple[Path, str | None]] = [(root, None)]
    while stack:
        directory, enclosing = stack.pop()
        rel = _rel(root, directory)
        try:
            entries = sorted(os.scandir(directory), key=lambda e: e.name)
        except OSError:
            found.unreadable.append(rel)
            continue
        is_package = any(e.name == MANIFEST for e in entries)
        if is_package:
            found.packages.append(_Package(rel, directory))
            if enclosing is not None:
                found.nested.append(f"{rel} (inside package {enclosing})")
        for entry in entries:
            path = Path(entry.path)
            try:
                kind = _kind(path)
            except OSError:
                found.unreadable.append(_rel(root, path))
                continue
            if kind == "link":
                found.links.append(_rel(root, path))
            elif kind == "dir":
                stack.append((path, rel if is_package else enclosing))
            elif entry.name != MANIFEST and entry.name.lower() in ("method.yaml", "method.yml"):
                found.misnamed.append(_rel(root, path))
    found.packages.sort(key=lambda p: p.rel)
    for items in (found.links, found.nested, found.misnamed, found.unreadable):
        items.sort()
    return found


def _path_problem(root: Path, package_dir: Path, rel: str) -> tuple[Status, str] | None:
    """(status, why) if `rel` is not a safe, existing file inside the package, or None if it is.

    FAIL: unsafe, ambiguous, missing or outside the package. INCONCLUSIVE: an access
    failure stopped the check, so whether the file is there is unknown.
    """
    problem = _unsafe(rel)
    if problem is None:
        try:
            problem = _missing(root, package_dir, rel)
        except OSError as exc:
            return Status.INCONCLUSIVE, f"could not be checked ({type(exc).__name__})"
    return (Status.FAIL, problem) if problem else None


def _unsafe(rel: str) -> str | None:
    """Why `rel` is not a safe relative path, judged from its text alone."""
    if any(ord(c) < 32 or ord(c) == 127 for c in rel):
        return "contains control characters"
    if "\\" in rel:
        return "contains '\\'; use '/' as the separator"
    if rel.startswith("/"):
        return "is absolute"
    if ":" in rel:
        return "contains ':' (drive letter, alternate data stream or URL)"
    parts = rel.split("/")
    for part in parts:
        if part in ("", ".", ".."):
            return "contains an empty, '.' or '..' segment"
        if part[-1] in ". ":
            return "has a segment ending in '.' or a space (ambiguous on Windows)"
        if any(c in '<>"|?*' for c in part):
            return "contains a character reserved on Windows"
        if _RESERVED_NAME.fullmatch(part):
            return "uses a reserved Windows device name"
    return None


def _missing(root: Path, package_dir: Path, rel: str) -> str | None:
    """Why the safe path `rel` does not name a regular file inside the package, or None.
    Absence is decided by directory listings only. Raises OSError when the filesystem
    cannot answer."""
    current, kind = package_dir, "dir"
    for part in rel.split("/"):
        if kind != "dir":
            return "passes through something that is not a directory"
        names = os.listdir(current)
        if part not in names:
            if part.lower() in {n.lower() for n in names}:
                return "differs in letter case from the file on disk (breaks on case-sensitive systems)"
            return "does not exist"
        current = current / part
        kind = _kind(current)
        if kind == "link":
            return "passes through a symbolic link or junction"
    if kind != "file":
        return "is not a regular file"
    resolved = current.resolve(strict=True)
    if not (resolved.is_relative_to(package_dir.resolve(strict=True)) and resolved.is_relative_to(root)):
        return "resolves outside the package directory"
    return None


# --- checks ----------------------------------------------------------------

def _check_discovery(found: _Discovery) -> Finding:
    evidence = (
        [f"link, not followed: {p}" for p in found.links]
        + [f"nested package: {p}" for p in found.nested]
        + [f"misnamed manifest (must be exactly '{MANIFEST}'): {p}" for p in found.misnamed]
        + [f"could not be read, not examined: {p}" for p in found.unreadable]
    )
    if found.links or found.nested or found.misnamed:
        return Finding(
            Status.FAIL,
            "The registry root contains entries that are not allowed: symbolic links or junctions "
            "(never followed), packages nested inside other packages, or manifests with a "
            "non-canonical file name.",
            evidence,
            "Replace links with real files or directories, give each package its own directory, "
            f"and name manifests exactly '{MANIFEST}'.",
        )
    if found.unreadable:
        return Finding(
            Status.INCONCLUSIVE,
            "Some directories or entries could not be read, so any packages inside them were not examined.",
            evidence,
            "Make the directories readable and re-run.",
        )
    return Finding(Status.PASS, f"Walked the registry root without following links; found {len(found.packages)} package(s).")


def _check_load(pkg: _Package) -> Finding:
    path = pkg.dir / MANIFEST
    try:
        kind = _kind(path)
        if kind == "file":
            with path.open("rb") as fh:
                data = fh.read(safe_yaml.MAX_BYTES + 1)
    except OSError as exc:  # discovery listed it, so even FileNotFoundError is an access failure
        return Finding(Status.INCONCLUSIVE, "The manifest could not be read, so the package was not examined.",
                       [f"{pkg.manifest_rel}: {type(exc).__name__}"], "Make the file readable and re-run.")
    if kind == "link":
        return Finding(Status.FAIL, "The manifest is a symbolic link or junction and was not read.",
                       [pkg.manifest_rel], "Replace the link with a regular file.")
    if kind != "file":
        return Finding(Status.FAIL, "The manifest is not a regular file.", [pkg.manifest_rel],
                       f"'{MANIFEST}' must be a regular file.")
    try:
        pkg.manifest = safe_yaml.load(data)
    except safe_yaml.ManifestError as exc:
        return Finding(
            Status.FAIL,
            "The manifest is not valid under the restricted YAML subset (docs/decisions/0002-manifest-format.md).",
            [f"{pkg.manifest_rel}: {exc}"],
            "Fix the reported line. Quote identifiers, versions and dates; do not use anchors, "
            "aliases, tags or repeated keys.",
        )
    return Finding(Status.PASS, "Manifest parsed under the restricted YAML subset.")


def _check_schema(pkg: _Package) -> Finding:
    errors = sorted(_describe(e) for e in _validator("method").iter_errors(pkg.manifest))
    if errors:
        return Finding(
            Status.FAIL,
            f"The manifest does not conform to method schema version 1 ({len(errors)} problem(s)).",
            [f"{pkg.manifest_rel}: {e}" for e in errors],
            "Fix the listed fields. Unknown fields are rejected; identifiers, versions and dates must be quoted strings.",
        )
    pkg.schema_ok = True
    return Finding(Status.PASS, "The manifest conforms to method schema version 1.")


def _check_unique(pkg: _Package, index: dict[str, list[_Package]], incomplete: bool) -> Finding:
    method_id = pkg.manifest["id"]
    holders = index[method_id]
    if len(holders) == 1 and incomplete:
        return Finding(Status.INCONCLUSIVE,
                       f"No other schema-valid package declares method ID '{method_id}', but some packages "
                       "could not be read, so uniqueness is not confirmed.",
                       remediation="Make every package in the registry root readable and re-run.")
    if len(holders) == 1:
        return Finding(Status.PASS, f"Method ID '{method_id}' is declared by exactly one package.")
    return Finding(
        Status.FAIL,
        f"Method ID '{method_id}' is declared by {len(holders)} packages. Phase 1 registries allow one "
        "package per method ID whatever its version (docs/decisions/0005-version-resolution.md); "
        "no version is selected automatically.",
        [f"{h.manifest_rel} (version {h.manifest['version']})" for h in holders],
        "Keep exactly one package per method ID in this registry root.",
    )


def _check_paths(root: Path, pkg: _Package) -> Finding:
    manifest = pkg.manifest
    refs = [(f"documents/{k}", v) for k, v in sorted(manifest.get("documents", {}).items())]
    refs += [(f"reviews/{i}/evidence", r["evidence"]) for i, r in enumerate(manifest.get("reviews", []))]
    if not refs:
        return Finding(Status.NOT_APPLICABLE, "The manifest references no files.")
    problems = []  # (status, evidence); the manifest's value is not repeated, the field name locates it
    for where, rel in refs:
        found = _path_problem(root, pkg.dir, rel)
        if found:
            problems.append((found[0], f"{where}: {found[1]}"))
    if any(status is Status.FAIL for status, _ in problems):
        return Finding(
            Status.FAIL,
            "Some referenced paths are unsafe, ambiguous or missing.",
            [text for _, text in problems],
            "Use '/'-separated paths relative to the package directory that name existing regular "
            "files inside it, with exact letter case and no links.",
        )
    if problems:
        return Finding(Status.INCONCLUSIVE, "Some referenced paths could not be checked because of access failures.",
                       [text for _, text in problems], "Make the listed paths readable and re-run.")
    return Finding(Status.PASS, f"All {len(refs)} referenced file(s) exist inside the package.")


def _check_references(pkg: _Package, index: dict[str, list[_Package]], incomplete: bool) -> Finding:
    manifest = pkg.manifest
    related, checks = manifest.get("related_methods", []), manifest.get("checks", [])
    if not related and not checks:
        return Finding(Status.NOT_APPLICABLE, "The manifest declares no related methods or check references.")
    problems = []  # (status, evidence)
    for ref in related:
        holders = index.get(ref, [])
        if ref == manifest["id"]:
            problems.append((Status.FAIL, f"related_methods: '{ref}' refers to this package itself"))
        elif not holders and incomplete:  # a package that could not be read may declare it
            problems.append((Status.INCONCLUSIVE, f"related_methods: no schema-valid package has ID '{ref}', "
                                                  "and some packages could not be read"))
        elif not holders:
            problems.append((Status.FAIL, f"related_methods: no schema-valid package in this registry root has ID '{ref}'"))
        elif len(holders) > 1:
            problems.append((Status.FAIL, f"related_methods: '{ref}' is ambiguous; {len(holders)} packages declare it"))
        elif incomplete:  # ... or declare it a second time
            problems.append((Status.INCONCLUSIVE, f"related_methods: one schema-valid package has ID '{ref}', "
                                                  "but some packages could not be read"))
    seen = set()
    for i, check in enumerate(checks):
        check_id = check["id"]
        if check_id in seen:
            problems.append((Status.FAIL, f"checks/{i}: '{check_id}' is listed more than once"))
            continue
        seen.add(check_id)
        if check_id not in METHOD_CHECK_IDS:
            problems.append((Status.FAIL, f"checks/{i}: '{check_id}' is not a check registered in this ecoscience "
                                          "version; no implementation exists, so it cannot run"))
    texts = [text for _, text in problems]
    if any(status is Status.FAIL for status, _ in problems):
        return Finding(Status.FAIL, "Some references do not resolve.", texts,
                       "Reference only method IDs present in this registry root and check IDs registered in the ecoscience core.")
    if problems:
        return Finding(Status.INCONCLUSIVE, "Some related methods could not be resolved to exactly one package "
                       "because some packages could not be read.", texts, "Make every package in the registry root readable and re-run.")
    return Finding(Status.PASS, f"All {len(related)} related-method and {len(checks)} check reference(s) resolve.")


def _check_review(pkg: _Package) -> Finding:
    manifest = pkg.manifest
    state, version = manifest["review_state"], manifest["version"]
    kind = _REVIEW_KIND.get(state)
    if kind is None:
        return Finding(Status.NOT_APPLICABLE, f"review_state {state} makes no review claim to verify.")
    records = [(i, r) for i, r in enumerate(manifest.get("reviews", [])) if r["kind"] == kind]
    current = [(i, r) for i, r in records if r["method_version"] == version]
    if current:  # records are located by index; reviewer names are not repeated
        return Finding(
            Status.PASS,
            f"A {kind} review record exists for version {version}. Software cannot verify that the "
            "review took place or was adequate; a person must confirm it.",
            [f"reviews/{i}: {kind} review of {version} dated {r['date']}" for i, r in current],
            requires_human_review=True,
        )
    evidence = [f"reviews/{i}: {kind} review recorded for version {r['method_version']}, not {version}"
                for i, r in records]
    return Finding(
        Status.FAIL,
        f"review_state {state} requires a {kind} review record for the current version {version}.",
        evidence or [f"no {kind} review records"],
        f"Record a {kind} review of version {version} with its evidence, or set review_state to DRAFT. "
        "A new version needs a new review.",
    )


# --- orchestration ---------------------------------------------------------

def _safely(fn, *args) -> Finding:
    """Run a check; a crash or invalid result becomes ERROR, never PASS and never nothing."""
    try:
        finding = fn(*args)
        if not (isinstance(finding, Finding) and isinstance(finding.status, Status) and finding.rationale):
            raise TypeError(f"check returned an invalid result: {type(finding).__name__}")
        return finding
    except Exception as exc:
        return Finding(
            Status.ERROR,
            "The check failed to execute or returned an invalid result. This is a defect in "
            "ecoscience, not a finding about the package.",
            [f"{type(exc).__name__} (message not shown)"],  # the message can carry input or paths
            "Report this defect. The package was not assessed by this check.",
        )


def _result(check_id: str, subject: Subject, finding: Finding) -> CheckResult:
    return CheckResult(check_id, CHECK_VERSION, PHASE, subject, finding.status, Requirement.MANDATORY,
                       finding.rationale, cap(finding.evidence), finding.remediation, finding.requires_human_review)


def _gate(findings: dict[str, Finding]) -> Finding | None:
    """NOT_RUN finding if a prerequisite did not pass."""
    for check_id, finding in findings.items():
        if finding.status is not Status.PASS:
            return Finding(Status.NOT_RUN, f"Not run because prerequisite check {check_id} reported {finding.status}.")
    return None


def validate_registry(root: Path, command: str = "validate-packages") -> Report:
    """Discover and validate every package under `root`.

    The CLI rejects a root that does not exist before calling this. A root that cannot
    be resolved or read is reported as unreadable (INCONCLUSIVE).
    """
    try:
        root = root.resolve(strict=True)
    except OSError:
        found = _Discovery(unreadable=["."])
    else:
        found = _discover(root)
    results = [_result("registry.discovery", Subject("registry", "."), _safely(_check_discovery, found))]

    findings: dict[str, dict[str, Finding]] = {}
    for pkg in found.packages:
        f = findings[pkg.rel] = {"package.manifest-load": _safely(_check_load, pkg)}
        f["package.manifest-schema"] = _gate(f) or _safely(_check_schema, pkg)

    index: dict[str, list[_Package]] = {}
    for pkg in found.packages:
        if pkg.schema_ok:
            index.setdefault(pkg.manifest["id"], []).append(pkg)
    # Packages that could not be read (unreadable entries, or a manifest left INCONCLUSIVE or
    # ERROR) may declare any ID, so the index cannot show that an ID is absent or unique.
    incomplete = bool(found.unreadable) or any(
        finding.status in (Status.INCONCLUSIVE, Status.ERROR) for f in findings.values() for finding in f.values())

    packages = []
    for pkg in found.packages:
        f = findings[pkg.rel]
        gate = _gate(f)
        f["package.unique-id"] = gate or _safely(_check_unique, pkg, index, incomplete)
        f["package.paths"] = gate or _safely(_check_paths, root, pkg)
        f["package.references"] = gate or _safely(_check_references, pkg, index, incomplete)
        f["package.review-state"] = gate or _safely(_check_review, pkg)

        subject = Subject("package", pkg.rel, pkg.method_id)
        package_results = [_result(check_id, subject, finding) for check_id, finding in f.items()]
        results += package_results
        manifest = pkg.manifest if pkg.schema_ok else {}
        packages.append({
            "path": pkg.rel,
            "method_id": manifest.get("id"),
            "method_version": manifest.get("version"),
            "title": manifest.get("title"),
            "review_state": manifest.get("review_state"),
            "has_blocking_findings": any(r.blocking for r in package_results),
        })
    return Report(command, packages, results)
