"""Registry discovery and package checks. Expected results are specified by hand."""

import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from ecoscience import registry
from ecoscience.registry import Finding, validate_registry
from ecoscience.results import Outcome, Status

FIXTURES = Path(__file__).parent / "fixtures" / "registries"
PASS, FAIL, NA, NOT_RUN = Status.PASS, Status.FAIL, Status.NOT_APPLICABLE, Status.NOT_RUN
PACKAGE_CHECKS = ["package.manifest-load", "package.manifest-schema", "package.unique-id",
                  "package.paths", "package.references", "package.review-state"]
DOWNSTREAM = PACKAGE_CHECKS[2:]


def statuses(report):
    return {(r.subject.path, r.check_id): r.status for r in report.results}


def evidence(result):
    return "\n".join(result.evidence)


# --- committed fixture registries -------------------------------------------

def test_valid_fixture_registry():
    report = validate_registry(FIXTURES / "valid")
    assert (report.outcome, report.exit_code) == (Outcome.NO_BLOCKING_FINDINGS, 0)
    assert report.packages == [
        {"path": "alpha", "method_id": "fixture.alpha", "method_version": "0.1.0",
         "title": "FIXTURE alpha: synthetic package, not a scientific method",
         "review_state": "DRAFT", "has_blocking_findings": False},
        {"path": "group/beta", "method_id": "fixture.beta", "method_version": "1.10.0",
         "title": "FIXTURE beta: synthetic package, not a scientific method",
         "review_state": "DRAFT", "has_blocking_findings": False},
    ]
    assert statuses(report) == {
        (".", "registry.discovery"): PASS,
        ("alpha", "package.manifest-load"): PASS,
        ("alpha", "package.manifest-schema"): PASS,
        ("alpha", "package.unique-id"): PASS,
        ("alpha", "package.paths"): PASS,
        ("alpha", "package.references"): NA,
        ("alpha", "package.review-state"): NA,
        ("group/beta", "package.manifest-load"): PASS,
        ("group/beta", "package.manifest-schema"): PASS,
        ("group/beta", "package.unique-id"): PASS,
        ("group/beta", "package.paths"): NA,
        ("group/beta", "package.references"): PASS,
        ("group/beta", "package.review-state"): NA,
    }


EXPECTED_INVALID_MIXED = {
    ("bad-path", "package.paths"): FAIL,
    ("broken-ref", "package.references"): FAIL,
    ("dup-a", "package.unique-id"): FAIL,
    ("dup-b", "package.unique-id"): FAIL,
    ("review-stale", "package.review-state"): FAIL,
    ("schema-error", "package.manifest-schema"): FAIL,
    **{("schema-error", c): NOT_RUN for c in DOWNSTREAM},
    ("yaml-error", "package.manifest-load"): FAIL,
    ("yaml-error", "package.manifest-schema"): NOT_RUN,
    **{("yaml-error", c): NOT_RUN for c in DOWNSTREAM},
}


def test_invalid_mixed_registry(find):
    report = validate_registry(FIXTURES / "invalid-mixed")
    assert (report.outcome, report.exit_code) == (Outcome.BLOCKED, 1)
    findings = {k: v for k, v in statuses(report).items() if v not in (PASS, NA)}
    assert findings == EXPECTED_INVALID_MIXED
    # Invalid packages are reported, never silently dropped.
    assert [(p["path"], p["has_blocking_findings"]) for p in report.packages] == [
        ("bad-path", True), ("broken-ref", True), ("dup-a", True), ("dup-b", True),
        ("good", False), ("review-stale", True), ("schema-error", True), ("yaml-error", True),
    ]
    dup = find(report, "package.unique-id", "dup-a")
    assert dup.evidence == ("dup-a/method.yaml (version 0.1.0)", "dup-b/method.yaml (version 0.2.0)")
    assert find(report, "package.manifest-load", "yaml-error").evidence == (
        "yaml-error/method.yaml: line 7, column 1: duplicate key (first defined on line 3)",)
    schema = evidence(find(report, "package.manifest-schema", "schema-error"))
    assert "(top level): 'title' is a required property" in schema
    assert "(top level): 1 unknown field(s), not repeated here; allowed: schema_version, id, version, title, review_state, documents, related_methods, checks, reviews" in schema
    assert "titel" not in schema
    assert "version: does not match the required format" in schema
    assert find(report, "package.manifest-schema", "schema-error").subject.method_id is None
    assert "'..' segment" in evidence(find(report, "package.paths", "bad-path"))
    refs = evidence(find(report, "package.references", "broken-ref"))
    assert "no schema-valid package in this registry root has ID 'fixture.does-not-exist'" in refs
    assert "'fixture.unregistered-check' is not a check registered" in refs
    assert "scientific review recorded for version 0.1.0, not 0.2.0" in evidence(
        find(report, "package.review-state", "review-stale"))


def test_registry_never_executes_package_code(tmp_path):
    reg = tmp_path / "reg"
    shutil.copytree(FIXTURES / "code-marker", reg)
    before = set(sys.modules)
    report = validate_registry(reg)
    assert report.outcome is Outcome.NO_BLOCKING_FINDINGS
    assert list(reg.rglob("EXECUTED.marker")) == []
    assert not [m for m in set(sys.modules) - before if "run_me" in m or "implementations" in m]

    # Positive control: the marker mechanism is live when the code really runs.
    control = tmp_path / "control"
    shutil.copytree(FIXTURES / "code-marker", control)
    subprocess.run([sys.executable, "-I", str(control / "marker-pkg/implementations/run_me.py")], check=True)
    assert (control / "marker-pkg/EXECUTED.marker").exists()


def test_output_is_deterministic_and_location_independent(tmp_path, monkeypatch):
    first = validate_registry(FIXTURES / "invalid-mixed").to_dict()
    copy = tmp_path / "elsewhere"
    shutil.copytree(FIXTURES / "invalid-mixed", copy)
    real_scandir = os.scandir
    monkeypatch.setattr(os, "scandir", lambda p: reversed(list(real_scandir(p))))
    assert validate_registry(copy).to_dict() == first


# --- empty and unusual roots -------------------------------------------------

def test_empty_root_is_not_presented_as_validated(root):
    (root / "README.txt").write_text("not a package\n")
    report = validate_registry(root)  # validate-packages
    assert (report.outcome, report.exit_code) == (Outcome.NO_PACKAGES, 4)  # nothing was validated
    assert report.packages == []
    assert statuses(report) == {(".", "registry.discovery"): PASS}  # no finding is manufactured
    listing = validate_registry(root, "list")
    assert (listing.outcome, listing.exit_code) == (Outcome.NO_PACKAGES, 0)


def test_unreadable_directory_is_unresolved(root, make_pkg, manifest, monkeypatch):
    make_pkg("ok", manifest())
    (root / "locked").mkdir()
    real_scandir = os.scandir

    def scandir(path):
        if os.fspath(path).endswith("locked"):
            raise PermissionError("denied")
        return real_scandir(path)

    monkeypatch.setattr(os, "scandir", scandir)
    report = validate_registry(root)
    disc = report.results[0]
    assert (disc.check_id, disc.status) == ("registry.discovery", Status.INCONCLUSIVE)
    assert disc.evidence == ("could not be read, not examined: locked",)
    assert (report.outcome, report.exit_code) == (Outcome.UNRESOLVED, 4)


def test_nested_package_is_reported_and_both_validated(root, make_pkg, manifest, find):
    make_pkg("outer", manifest(id="fixture.outer"))
    make_pkg("outer/examples/inner", manifest(id="fixture.inner"))
    report = validate_registry(root)
    disc = find(report, "registry.discovery", ".")
    assert disc.status is FAIL
    assert disc.evidence == ("nested package: outer/examples/inner (inside package outer)",)
    assert [p["path"] for p in report.packages] == ["outer", "outer/examples/inner"]
    assert report.exit_code == 1


@pytest.mark.parametrize("name", ["Method.yaml", "METHOD.YAML", "method.yml"])
def test_misnamed_manifest_is_reported(root, manifest, find, name):
    (root / "pkg").mkdir()
    (root / "pkg" / name).write_text(manifest())
    report = validate_registry(root)
    assert find(report, "registry.discovery", ".").evidence == (
        f"misnamed manifest (must be exactly 'method.yaml'): pkg/{name}",)
    assert report.packages == [] and report.exit_code == 1


def test_manifest_that_is_a_directory(root, find):
    (root / "pkg" / "method.yaml").mkdir(parents=True)
    report = validate_registry(root)
    assert find(report, "package.manifest-load", "pkg").status is FAIL
    assert report.exit_code == 1


def fifo_at(monkeypatch, suffix):
    """Make os.lstat describe paths ending in `suffix` as a FIFO (named pipe). Opening a real
    FIFO blocks until a writer appears, so the registry must never open one."""
    real = os.lstat

    def fake(path, *args, **kwargs):
        st = real(path, *args, **kwargs)
        if not os.fspath(path).replace("\\", "/").endswith(suffix):
            return st
        fields = [stat.S_IFIFO | 0o644, *st[1:10]]
        return os.stat_result(fields, {k: getattr(st, k) for k in ("st_file_attributes", "st_reparse_tag")
                                       if hasattr(st, k)})

    monkeypatch.setattr(os, "lstat", fake)


def test_manifest_that_is_a_fifo_is_not_read(root, make_pkg, manifest, find, monkeypatch):
    make_pkg("pkg", manifest())
    fifo_at(monkeypatch, "pkg/method.yaml")
    load = find(validate_registry(root), "package.manifest-load", "pkg")
    assert (load.status, load.rationale) == (FAIL, "The manifest is not a regular file.")


def test_referenced_fifo_is_not_a_regular_file(root, make_pkg, manifest, find, monkeypatch):
    make_pkg("pkg", manifest(extra='documents:\n  methodology: "m.md"\n'), files=["m.md"])
    fifo_at(monkeypatch, "pkg/m.md")
    paths = find(validate_registry(root), "package.paths", "pkg")
    assert (paths.status, paths.evidence) == (FAIL, ("documents/methodology: is not a regular file",))


def test_linked_directory_is_not_followed(root, tmp_path, make_pkg, manifest, links, find):
    outside = tmp_path / "outside"
    (outside / "hidden").mkdir(parents=True)
    (outside / "hidden" / "method.yaml").write_text(manifest(id="fixture.hidden"))
    make_pkg("real", manifest(id="fixture.real"))
    links.junction(outside, root / "linked")
    report = validate_registry(root)
    disc = find(report, "registry.discovery", ".")
    assert disc.status is FAIL and disc.evidence == ("link, not followed: linked",)
    assert [p["path"] for p in report.packages] == ["real"]  # nothing behind the link was read


def test_symlinked_directory_is_not_followed(root, tmp_path, manifest, links, find):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "method.yaml").write_text(manifest(id="fixture.hidden"))
    links.symlink(outside, root / "linked", is_dir=True)
    report = validate_registry(root)
    assert find(report, "registry.discovery", ".").evidence == ("link, not followed: linked",)
    assert report.packages == [] and report.exit_code == 1


def test_symlinked_manifest_is_not_read(root, tmp_path, manifest, links, find):
    target = tmp_path / "elsewhere.yaml"
    target.write_text(manifest())
    (root / "pkg").mkdir()
    links.symlink(target, root / "pkg" / "method.yaml")
    report = validate_registry(root)
    load = find(report, "package.manifest-load", "pkg")
    assert load.status is FAIL and "symbolic link" in load.rationale


def test_only_a_link_in_root_is_blocked_not_empty(root, tmp_path, links):
    (tmp_path / "outside").mkdir()
    links.junction(tmp_path / "outside", root / "linked")
    report = validate_registry(root)
    assert (report.outcome, report.exit_code) == (Outcome.BLOCKED, 1)


# --- schema ------------------------------------------------------------------

BASE = {
    "schema_version": "schema_version: 1",
    "id": 'id: "fixture.test"',
    "version": 'version: "0.1.0"',
    "title": 'title: "FIXTURE test package (synthetic)"',
    "review_state": 'review_state: "DRAFT"',
}


def text_with(**fields):
    lines = dict(BASE)
    extra = fields.pop("extra", "")
    for key, value in fields.items():
        if value is None:
            lines.pop(key)
        else:
            lines[key] = value
    return "\n".join(lines.values()) + "\n" + extra


REVIEW = ('reviews:\n  - kind: "technical"\n    reviewer: "synthetic test reviewer (no review occurred)"\n'
          '    date: {date}\n    method_version: "0.1.0"\n    evidence: "review.md"\n')

SCHEMA_CASES = [
    pytest.param(text_with(id=None), "(top level): 'id' is a required property", id="missing-id"),
    pytest.param(text_with(schema_version=None), "'schema_version' is a required property", id="missing-schema-version"),
    pytest.param(text_with(extra='titel: "x"\n'), "(top level): 1 unknown field(s), not repeated here; allowed: schema_version, id,",
                 id="unknown-field"),
    pytest.param(text_with(extra='checks:\n  - id: "fixture.c"\n    requirement: "mandatory"\n    severity: "high"\n'),
                 "checks/0: 1 unknown field(s), not repeated here; allowed: id, requirement", id="unknown-nested-field"),
    pytest.param(text_with(extra='documents:\n  tutorial: "t.md"\n  extra: "e.md"\n'),
                 "documents: 2 unknown field(s), not repeated here; allowed: methodology, assumptions", id="unknown-document-role"),
    pytest.param(text_with(schema_version="schema_version: 2"), "schema_version: must be 1", id="unsupported-schema-version"),
    pytest.param(text_with(schema_version='schema_version: "1"'), "schema_version: expected integer but found string", id="schema-version-string"),
    pytest.param(text_with(schema_version="schema_version: true"), "schema_version: expected integer but found boolean", id="schema-version-boolean"),
    pytest.param(text_with(version="version: 1.2"), "version: expected string but found number; quote the value", id="version-unquoted-number"),
    pytest.param(text_with(version="version: 1"), "version: expected string but found integer", id="version-integer"),
    *[pytest.param(text_with(version=f'version: "{v}"'), "version: does not match the required format", id=f"version-{v!r}")
      for v in ["1.0", "v1.0.0", "01.0.0", "1.0.0+build.1", "1.0.0\\n", ""]],
    *[pytest.param(text_with(id=f'id: "{v}"'), "id: does not match the required format", id=f"id-{v!r}")
      for v in ["Forest.pairing", "pairing", "forest..pairing", "forest.pairing-", "forest.-x",
                "forest_inventory.x", "1forest.x", "forest.x\\n", "con.x", "forest.nul", "forest.com1"]],
    pytest.param(text_with(id='id: "a.' + "b" * 200 + '"'), "id: length must be at most 128", id="id-too-long"),
    pytest.param(text_with(id="id: 12"), "id: expected string but found integer", id="id-integer"),
    pytest.param(text_with(review_state='review_state: "REVIEWED"'), "review_state: must be one of", id="review-state-unknown"),
    pytest.param(text_with(review_state='review_state: "draft"'), "review_state: must be one of", id="review-state-lowercase"),
    pytest.param(text_with(title='title: "FIXTURE\\tTab"'), "title: contains disallowed characters", id="title-control-char"),
    pytest.param(text_with(title='title: ""'), "title: length must be at least 1", id="title-empty"),
    pytest.param(text_with(extra='related_methods: ["fixture.a", "fixture.a"]\n'), "related_methods: contains duplicate entries", id="related-duplicates"),
    pytest.param(text_with(extra='checks:\n  - id: "fixture.c"\n    requirement: "required"\n'),
                 "checks/0/requirement: must be one of: mandatory, advisory", id="requirement-invalid"),
    pytest.param(text_with(extra=REVIEW.format(date='"2026-02-30"')), "reviews/0/date: is not a valid date", id="review-date-impossible"),
    pytest.param(text_with(extra=REVIEW.format(date='"2026-2-3"')), "reviews/0/date: does not match the required format", id="review-date-format"),
    pytest.param(text_with(extra='reviews:\n  - kind: "scientific"\n    reviewer: "x"\n    date: "2026-01-01"\n    method_version: "0.1.0"\n'),
                 "reviews/0: 'evidence' is a required property", id="review-missing-evidence"),
    pytest.param("- a\n- b\n", "(top level): expected object but found array", id="top-level-list"),
]


@pytest.mark.parametrize("text, fragment", SCHEMA_CASES)
def test_schema_violations(root, make_pkg, find, text, fragment):
    make_pkg("pkg", text, files=["review.md"])
    report = validate_registry(root)
    schema = find(report, "package.manifest-schema", "pkg")
    assert schema.status is FAIL
    assert fragment in evidence(schema)
    assert all(find(report, c, "pkg").status is NOT_RUN for c in DOWNSTREAM)
    assert report.exit_code == 1


@pytest.mark.parametrize("text, fragment", [
    (text_with(version="version: 1.10"), "would be read as a number"),
    (text_with(schema_version="schema_version: 01"), "quote it"),
    (text_with(review_state="review_state: yes"), "YAML 1.1"),
    (text_with(extra='id: "fixture.test"\n'), "duplicate key (first defined on line 2)"),
    # PyYAML raises a plain ValueError here; it is a malformed manifest, not an ecoscience defect.
    (text_with(title='title: "\\UFFFFFFFF"'), "YAML could not be read"),
])
def test_yaml_pitfalls_fail_at_load(root, make_pkg, find, text, fragment):
    make_pkg("pkg", text)
    report = validate_registry(root)
    load = find(report, "package.manifest-load", "pkg")
    assert load.status is FAIL and fragment in evidence(load)
    assert find(report, "package.manifest-schema", "pkg").status is NOT_RUN


# --- unique IDs and references -----------------------------------------------

def test_duplicate_ids_report_every_location(root, make_pkg, manifest, find):
    make_pkg("a", manifest(id="fixture.same", version="0.1.0"))
    make_pkg("b", manifest(id="fixture.same", version="0.1.0"))
    make_pkg("c/d", manifest(id="fixture.same", version="2.0.0"))
    make_pkg("user", manifest(id="fixture.user", extra='related_methods: ["fixture.same"]\n'))
    report = validate_registry(root)
    expected = ("a/method.yaml (version 0.1.0)", "b/method.yaml (version 0.1.0)", "c/d/method.yaml (version 2.0.0)")
    for path in ("a", "b", "c/d"):
        result = find(report, "package.unique-id", path)
        assert result.status is FAIL and result.evidence == expected
    refs = find(report, "package.references", "user")
    assert refs.status is FAIL and refs.evidence == ("related_methods: 'fixture.same' is ambiguous; 3 packages declare it",)


def test_reference_problems(root, make_pkg, manifest, find):
    make_pkg("broken", "schema_version: 1\nid: \"fixture.invalid\"\n")  # schema-invalid target
    make_pkg("pkg", manifest(id="fixture.pkg", extra=(
        'related_methods: ["fixture.pkg", "fixture.invalid", "fixture.absent"]\n'
        'checks:\n  - id: "fixture.check"\n    requirement: "mandatory"\n'
        '  - id: "fixture.check"\n    requirement: "advisory"\n'
    )))
    refs = find(validate_registry(root), "package.references", "pkg")
    assert refs.status is FAIL
    assert refs.evidence == (
        "related_methods: 'fixture.pkg' refers to this package itself",
        "related_methods: no schema-valid package in this registry root has ID 'fixture.invalid'",
        "related_methods: no schema-valid package in this registry root has ID 'fixture.absent'",
        "checks/0: 'fixture.check' is not a check registered in this ecoscience version; no implementation exists, so it cannot run",
        "checks/1: 'fixture.check' is listed more than once",
    )


# A package that could not be read may declare any ID, so an ID that no readable package
# declares is unresolved (INCONCLUSIVE, exit 4), and uniqueness is not confirmed.

def test_reference_to_a_package_that_could_not_be_read_is_unresolved(root, make_pkg, manifest, find, unreadable):
    make_pkg("a", manifest(id="fixture.a", extra='related_methods: ["fixture.b"]\n'))
    b = make_pkg("b", manifest(id="fixture.b"))
    with unreadable(b / "method.yaml"):
        report = validate_registry(root)
    assert find(report, "package.manifest-load", "b").status is Status.INCONCLUSIVE
    refs = find(report, "package.references", "a")
    assert (refs.status, refs.evidence) == (
        Status.INCONCLUSIVE, ("related_methods: no schema-valid package has ID 'fixture.b', and some packages "
                              "could not be read",))
    assert find(report, "package.unique-id", "a").status is Status.INCONCLUSIVE  # b might declare fixture.a
    assert (report.outcome, report.exit_code) == (Outcome.UNRESOLVED, 4)


def test_reference_with_one_readable_holder_is_not_confirmed(root, make_pkg, manifest, find, unreadable):
    make_pkg("a", manifest(id="fixture.a", extra='related_methods: ["fixture.b"]\n'))
    make_pkg("b", manifest(id="fixture.b"))
    c = make_pkg("c", manifest(id="fixture.c"))
    with unreadable(c / "method.yaml"):  # c might also declare fixture.b
        refs = find(validate_registry(root), "package.references", "a")
    assert (refs.status, refs.evidence) == (
        Status.INCONCLUSIVE, ("related_methods: one schema-valid package has ID 'fixture.b', but some packages "
                              "could not be read",))


def test_duplicates_among_readable_packages_stay_failures(root, make_pkg, manifest, find, unreadable):
    make_pkg("b1", manifest(id="fixture.b"))
    make_pkg("b2", manifest(id="fixture.b"))
    make_pkg("user", manifest(id="fixture.user", extra='related_methods: ["fixture.b"]\n'))
    c = make_pkg("c", manifest(id="fixture.c"))
    with unreadable(c / "method.yaml"):
        report = validate_registry(root)
    assert find(report, "package.unique-id", "b1").status is FAIL
    assert find(report, "package.unique-id", "b2").status is FAIL
    refs = find(report, "package.references", "user")
    assert (refs.status, refs.evidence) == (FAIL, ("related_methods: 'fixture.b' is ambiguous; 2 packages declare it",))
    assert report.exit_code == 1


def test_package_whose_schema_check_crashed_counts_as_unread(root, make_pkg, manifest, find, monkeypatch):
    make_pkg("a", manifest(id="fixture.a", extra='related_methods: ["fixture.b"]\n'))
    make_pkg("b", manifest(id="fixture.b"))
    real = registry._check_schema
    monkeypatch.setattr(registry, "_check_schema", lambda pkg: 1 / 0 if pkg.rel == "b" else real(pkg))
    report = validate_registry(root)
    assert find(report, "package.manifest-schema", "b").status is Status.ERROR
    assert find(report, "package.references", "a").status is Status.INCONCLUSIVE
    assert find(report, "package.unique-id", "a").status is Status.INCONCLUSIVE
    assert report.exit_code == 3


def test_unreadable_directory_leaves_references_and_uniqueness_unresolved(root, make_pkg, manifest, find, monkeypatch):
    make_pkg("a", manifest(id="fixture.a", extra='related_methods: ["fixture.b"]\n'))
    make_pkg("locked/b", manifest(id="fixture.b"))
    deny(monkeypatch, "/locked", PermissionError(13, "denied"), "scandir")
    report = validate_registry(root)
    assert statuses(report) == {
        (".", "registry.discovery"): Status.INCONCLUSIVE,
        ("a", "package.manifest-load"): PASS, ("a", "package.manifest-schema"): PASS,
        ("a", "package.unique-id"): Status.INCONCLUSIVE, ("a", "package.paths"): NA,
        ("a", "package.references"): Status.INCONCLUSIVE, ("a", "package.review-state"): NA,
    }
    assert report.exit_code == 4


def test_real_reference_failure_outranks_an_unresolved_one(root, make_pkg, manifest, find, unreadable):
    make_pkg("a", manifest(id="fixture.a", extra='related_methods: ["fixture.b", "fixture.a"]\n'))
    b = make_pkg("b", manifest(id="fixture.b"))
    with unreadable(b / "method.yaml"):
        refs = find(validate_registry(root), "package.references", "a")
    assert refs.status is FAIL
    assert refs.evidence == (  # in the manifest's order
        "related_methods: no schema-valid package has ID 'fixture.b', and some packages could not be read",
        "related_methods: 'fixture.a' refers to this package itself")


def test_registered_check_reference_resolves(root, make_pkg, manifest, find, monkeypatch):
    monkeypatch.setattr(registry, "METHOD_CHECK_IDS", frozenset({"fixture.registered-check"}))
    make_pkg("pkg", manifest(extra='checks:\n  - id: "fixture.registered-check"\n    requirement: "advisory"\n'))
    report = validate_registry(root)
    assert find(report, "package.references", "pkg").status is PASS
    assert report.exit_code == 0


def test_no_checks_are_registered_in_phase_1():
    assert registry.METHOD_CHECK_IDS == frozenset()


# --- paths -------------------------------------------------------------------

PATH_CASES = [
    ("../escape.md", "'..' segment"),
    ("docs/../methodology.md", "'..' segment"),
    ("./methodology.md", "'.' or '..' segment"),
    ("docs//inner.md", "empty"),
    ("docs/", "empty"),
    ("/etc/passwd", "is absolute"),
    ("//server/share/m.md", "is absolute"),
    ("C:/Windows/win.ini", "contains ':'"),
    ("C:methodology.md", "contains ':'"),
    ("methodology.md:stream", "contains ':'"),
    ("https://example.invalid/m.md", "contains ':'"),
    ("C:\\Windows\\win.ini", "contains '\\'"),
    ("\\\\server\\share\\m.md", "contains '\\'"),
    ("docs\\inner.md", "contains '\\'"),
    ("methodology.md.", "ending in '.'"),
    ("methodology.md ", "ending in '.' or a space"),
    ("nul", "reserved Windows device name"),
    ("con.md", "reserved Windows device name"),
    ("docs/COM1.txt", "reserved Windows device name"),
    ("m?.md", "reserved on Windows"),
    ("missing.md", "does not exist"),
    ("docs", "is not a regular file"),
    ("methodology.md/x", "passes through something that is not a directory"),
    ("Methodology.md", "letter case"),
]


@pytest.mark.parametrize("path, fragment", PATH_CASES, ids=[repr(c[0]) for c in PATH_CASES])
def test_unsafe_or_missing_paths(root, make_pkg, manifest, find, path, fragment):
    make_pkg("pkg", manifest(extra=f"documents:\n  methodology: '{path}'\n"),
             files=["methodology.md", "docs/inner.md"])
    report = validate_registry(root)
    paths = find(report, "package.paths", "pkg")
    assert paths.status is FAIL
    assert paths.evidence[0].startswith("documents/methodology: ")
    assert fragment in paths.evidence[0]
    assert path not in paths.evidence[0]  # the manifest's value is not repeated; the field name locates it
    assert report.exit_code == 1


def test_path_through_junction_is_rejected(root, tmp_path, make_pkg, manifest, links, find):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "m.md").write_text("outside the package\n")
    pkg = make_pkg("pkg", manifest(extra='documents:\n  methodology: "docs/m.md"\n'))
    links.junction(outside, pkg / "docs")
    report = validate_registry(root)
    assert "passes through a symbolic link or junction" in evidence(find(report, "package.paths", "pkg"))
    assert find(report, "registry.discovery", ".").evidence == ("link, not followed: pkg/docs",)


def test_path_through_symlink_is_rejected(root, tmp_path, make_pkg, manifest, links, find):
    outside = tmp_path / "outside.md"
    outside.write_text("outside the package\n")
    pkg = make_pkg("pkg", manifest(extra='documents:\n  methodology: "m.md"\n'))
    links.symlink(outside, pkg / "m.md")
    report = validate_registry(root)
    assert "passes through a symbolic link or junction" in evidence(find(report, "package.paths", "pkg"))


# --- review state ------------------------------------------------------------

def review(kind, version, evidence_file="review.md"):
    return (f'  - kind: "{kind}"\n    reviewer: "synthetic test reviewer (no review occurred)"\n'
            f'    date: "2026-01-15"\n    method_version: "{version}"\n    evidence: "{evidence_file}"\n')


@pytest.mark.parametrize("state, reviews, expected, fragment", [
    ("SCIENTIFICALLY_REVIEWED", "", FAIL, "no scientific review records"),
    ("SCIENTIFICALLY_REVIEWED", review("technical", "0.1.0"), FAIL, "no scientific review records"),
    ("SCIENTIFICALLY_REVIEWED", review("scientific", "0.0.9"), FAIL, "scientific review recorded for version 0.0.9, not 0.1.0"),
    ("SCIENTIFICALLY_REVIEWED", review("scientific", "0.1.0"), PASS, "scientific review of 0.1.0 dated 2026-01-15"),
    ("TECHNICALLY_TESTED", "", FAIL, "no technical review records"),
    ("TECHNICALLY_TESTED", review("scientific", "0.1.0"), FAIL, "no technical review records"),
    ("TECHNICALLY_TESTED", review("technical", "0.1.0"), PASS, "technical review of 0.1.0"),
    ("DRAFT", review("technical", "0.1.0"), NA, ""),
    ("DEPRECATED", "", NA, ""),
])
def test_review_state(root, make_pkg, manifest, find, state, reviews, expected, fragment):
    extra = f"reviews:\n{reviews}" if reviews else ""
    make_pkg("pkg", manifest(review_state=state, extra=extra), files=["review.md"])
    result = find(validate_registry(root), "package.review-state", "pkg")
    assert result.status is expected
    assert fragment in evidence(result)
    assert "synthetic test reviewer" not in evidence(result)  # reviewer names are not repeated
    # A passing review claim is never self-certifying: a person must confirm it.
    assert result.requires_human_review is (expected is PASS)


@pytest.mark.parametrize("reviews, expected, located", [
    (review("technical", "0.1.0") + review("scientific", "0.1.0"), PASS,
     ("reviews/1: scientific review of 0.1.0 dated 2026-01-15",)),
    (review("technical", "0.1.0") + review("scientific", "0.0.9"), FAIL,
     ("reviews/1: scientific review recorded for version 0.0.9, not 0.1.0",)),
], ids=["pass", "fail"])
def test_review_records_are_located_by_their_position_in_the_list(root, make_pkg, manifest, find, reviews, expected,
                                                                   located):
    # The index counts every record, so the person confirming a review is sent to the right one.
    make_pkg("pkg", manifest(review_state="SCIENTIFICALLY_REVIEWED", extra=f"reviews:\n{reviews}"), files=["review.md"])
    result = find(validate_registry(root), "package.review-state", "pkg")
    assert (result.status, result.evidence) == (expected, located)


def test_review_evidence_file_must_exist(root, make_pkg, manifest, find):
    make_pkg("pkg", manifest(review_state="SCIENTIFICALLY_REVIEWED",
                             extra="reviews:\n" + review("scientific", "0.1.0", "missing.md")))
    report = validate_registry(root)
    paths = find(report, "package.paths", "pkg")
    assert paths.status is FAIL
    assert paths.evidence == ("reviews/0/evidence: does not exist",)


# --- missing paths versus access failures (decision 3) -------------------------

NOT_READY = OSError(0, "device not ready", None, 21)  # Windows ERROR_NOT_READY; pathlib called it "missing"


def deny(monkeypatch, suffix, error, *names):
    """Make os.<name>(path) raise `error` for paths ending in `suffix` (POSIX separators)."""
    for name in names:
        real = getattr(os, name)

        def fake(path, *args, _real=real, **kwargs):
            if os.fspath(path).replace("\\", "/").endswith(suffix):
                raise error
            return _real(path, *args, **kwargs)

        monkeypatch.setattr(os, name, fake)


def after_discovery(monkeypatch, action):
    """Run `action()` once discovery has finished, as if the filesystem changed during the run."""
    real = registry._discover

    def discover(root):
        found = real(root)
        action()
        return found

    monkeypatch.setattr(registry, "_discover", discover)


# A path is missing only when a listing of its directory lacks its name. Once listed, any
# error from inspecting it is an access failure: FileNotFoundError, for example, also comes
# from a path too long for the Windows API, or from a network share that dropped out.
LISTED_BUT_UNREADABLE = [PermissionError(13, "denied"), NOT_READY, FileNotFoundError(2, "not found"),
                         NotADirectoryError(20, "not a directory")]
LISTED_IDS = ["permission", "windows-not-ready", "not-found", "not-a-directory"]


@pytest.mark.parametrize("error", LISTED_BUT_UNREADABLE, ids=LISTED_IDS)
def test_manifest_whose_status_cannot_be_read(root, make_pkg, manifest, find, monkeypatch, error):
    make_pkg("pkg", manifest())
    after_discovery(monkeypatch, lambda: deny(monkeypatch, "pkg/method.yaml", error, "lstat", "stat"))
    report = validate_registry(root)
    assert find(report, "registry.discovery", ".").status is PASS
    load = find(report, "package.manifest-load", "pkg")
    assert (load.status, load.evidence) == (Status.INCONCLUSIVE, (f"pkg/method.yaml: {type(error).__name__}",))
    assert all(find(report, c, "pkg").status is NOT_RUN for c in PACKAGE_CHECKS[1:])
    assert (report.outcome, report.exit_code) == (Outcome.UNRESOLVED, 4)


def test_manifest_removed_during_validation_is_unresolved(root, make_pkg, manifest, find, monkeypatch):
    pkg = make_pkg("pkg", manifest())
    after_discovery(monkeypatch, (pkg / "method.yaml").unlink)  # a real removal, after discovery listed it
    report = validate_registry(root)
    load = find(report, "package.manifest-load", "pkg")
    assert (load.status, load.evidence) == (Status.INCONCLUSIVE, ("pkg/method.yaml: FileNotFoundError",))
    assert (report.outcome, report.exit_code) == (Outcome.UNRESOLVED, 4)


def test_unreadable_manifest_is_unresolved(root, make_pkg, manifest, find, unreadable):
    pkg = make_pkg("pkg", manifest())
    with unreadable(pkg / "method.yaml"):  # a real access failure, not a mock
        report = validate_registry(root)
    load = find(report, "package.manifest-load", "pkg")
    assert load.status is Status.INCONCLUSIVE
    assert load.evidence == ("pkg/method.yaml: PermissionError",)
    assert (report.outcome, report.exit_code) == (Outcome.UNRESOLVED, 4)


@pytest.mark.parametrize("error", LISTED_BUT_UNREADABLE, ids=LISTED_IDS)
def test_unlistable_directory_on_a_referenced_path_is_unresolved(root, make_pkg, manifest, find, monkeypatch, error):
    make_pkg("pkg", manifest(extra='documents:\n  methodology: "docs/m.md"\n'), files=["docs/m.md"])
    deny(monkeypatch, "pkg/docs", error, "listdir")  # docs was listed in pkg, then cannot be listed itself
    report = validate_registry(root)
    paths = find(report, "package.paths", "pkg")
    assert paths.status is Status.INCONCLUSIVE
    assert paths.evidence == (
        f"documents/methodology: could not be checked ({type(error).__name__})",)
    assert (report.outcome, report.exit_code) == (Outcome.UNRESOLVED, 4)


def test_referenced_file_that_cannot_be_resolved_is_unresolved(root, make_pkg, manifest, find, monkeypatch):
    make_pkg("pkg", manifest(extra='documents:\n  methodology: "m.md"\n'), files=["m.md"])
    real_resolve = Path.resolve

    def resolve(self, strict=False):
        if self.name == "m.md":
            raise FileNotFoundError(2, "not found")
        return real_resolve(self, strict=strict)

    monkeypatch.setattr(Path, "resolve", resolve)
    paths = find(validate_registry(root), "package.paths", "pkg")
    assert (paths.status, paths.evidence) == (
        Status.INCONCLUSIVE, ("documents/methodology: could not be checked (FileNotFoundError)",))


@pytest.mark.parametrize("error", LISTED_BUT_UNREADABLE, ids=LISTED_IDS)
def test_referenced_file_whose_status_cannot_be_read_is_unresolved(root, make_pkg, manifest, find, monkeypatch, error):
    make_pkg("pkg", manifest(extra='documents:\n  methodology: "m.md"\n'), files=["m.md"])
    after_discovery(monkeypatch, lambda: deny(monkeypatch, "pkg/m.md", error, "lstat", "stat"))
    report = validate_registry(root)
    assert find(report, "registry.discovery", ".").status is PASS
    paths = find(report, "package.paths", "pkg")
    assert paths.status is Status.INCONCLUSIVE
    assert paths.evidence == (f"documents/methodology: could not be checked ({type(error).__name__})",)
    assert (report.outcome, report.exit_code) == (Outcome.UNRESOLVED, 4)


def test_referenced_file_removed_during_validation_is_unresolved(root, make_pkg, manifest, find, monkeypatch):
    pkg = make_pkg("pkg", manifest(extra='documents:\n  methodology: "m.md"\n'), files=["m.md"])
    real_listdir = os.listdir

    def listdir_then_remove(path):  # the file disappears between the listing and the inspection
        names = real_listdir(path)
        if Path(path).name == "pkg":
            (pkg / "m.md").unlink(missing_ok=True)
        return names

    after_discovery(monkeypatch, lambda: monkeypatch.setattr(os, "listdir", listdir_then_remove))
    paths = find(validate_registry(root), "package.paths", "pkg")
    assert (paths.status, paths.evidence) == (
        Status.INCONCLUSIVE, ("documents/methodology: could not be checked (FileNotFoundError)",))


def test_missing_document_outranks_an_unreadable_one(root, make_pkg, manifest, find, monkeypatch):
    make_pkg("pkg", manifest(extra='documents:\n  methodology: "docs/m.md"\n  assumptions: "absent.md"\n'),
             files=["docs/m.md"])
    deny(monkeypatch, "pkg/docs", PermissionError(13, "denied"), "listdir")
    report = validate_registry(root)
    paths = find(report, "package.paths", "pkg")
    assert paths.status is FAIL
    assert paths.evidence == (
        "documents/assumptions: does not exist",
        "documents/methodology: could not be checked (PermissionError)",
    )
    assert report.exit_code == 1


@pytest.mark.parametrize("error", [PermissionError(13, "denied"), FileNotFoundError(2, "not found")],
                         ids=["permission", "listed-then-not-found"])
def test_entry_whose_type_cannot_be_read_is_unresolved(root, make_pkg, manifest, monkeypatch, error):
    # Listed by scandir, so it was there: it is reported as not examined, never as absent.
    make_pkg("ok", manifest())
    (root / "mystery").mkdir()
    deny(monkeypatch, "/mystery", error, "lstat")
    report = validate_registry(root)
    disc = report.results[0]
    assert (disc.check_id, disc.status) == ("registry.discovery", Status.INCONCLUSIVE)
    assert disc.evidence == ("could not be read, not examined: mystery",)
    assert (report.outcome, report.exit_code) == (Outcome.UNRESOLVED, 4)


@pytest.mark.parametrize("command", ["validate-packages", "list"])
def test_root_that_cannot_be_resolved_is_unresolved(root, monkeypatch, command):
    real_resolve = Path.resolve

    def resolve(self, strict=False):
        if self == root:
            raise PermissionError(13, "denied")
        return real_resolve(self, strict=strict)

    monkeypatch.setattr(Path, "resolve", resolve)
    report = validate_registry(root, command)
    assert statuses(report) == {(".", "registry.discovery"): Status.INCONCLUSIVE}
    assert report.results[0].evidence == ("could not be read, not examined: .",)
    assert (report.outcome, report.exit_code) == (Outcome.UNRESOLVED, 4)


# --- check execution errors --------------------------------------------------

def test_crashing_check_becomes_error_not_pass(root, make_pkg, manifest, find, monkeypatch):
    def boom(*args):
        raise RuntimeError("boom")

    monkeypatch.setattr(registry, "_check_paths", boom)
    make_pkg("pkg", manifest())
    report = validate_registry(root)
    result = find(report, "package.paths", "pkg")
    assert result.status is Status.ERROR
    assert result.evidence == ("RuntimeError (message not shown)",)  # an exception message can carry input
    assert find(report, "package.references", "pkg").status is NA  # other checks still ran
    assert (report.outcome, report.exit_code) == (Outcome.BLOCKED, 3)


@pytest.mark.parametrize("bad_return", [None, "PASS", Finding("PASS", "looks fine"), Finding(Status.PASS, "")])
def test_invalid_check_result_becomes_error(root, make_pkg, manifest, find, monkeypatch, bad_return):
    monkeypatch.setattr(registry, "_check_review", lambda pkg: bad_return)
    make_pkg("pkg", manifest())
    report = validate_registry(root)
    assert find(report, "package.review-state", "pkg").status is Status.ERROR
    assert report.exit_code == 3


def test_error_in_prerequisite_marks_downstream_not_run(root, make_pkg, manifest, find, monkeypatch):
    monkeypatch.setattr(registry, "_check_schema", lambda pkg: 1 / 0)
    make_pkg("pkg", manifest())
    report = validate_registry(root)
    assert find(report, "package.manifest-schema", "pkg").status is Status.ERROR
    unique = find(report, "package.unique-id", "pkg")
    assert unique.status is NOT_RUN
    assert unique.rationale == "Not run because prerequisite check package.manifest-schema reported ERROR."
    assert report.exit_code == 3
