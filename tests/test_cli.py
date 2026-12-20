"""CLI behaviour: exit codes, clean JSON on stdout, safe text output."""

import errno
import io
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import jsonschema
import pytest

from ecoscience import cli, registry
from ecoscience.cli import main
from ecoscience.registry import load_schema
from ecoscience.results import CheckResult, Report, Requirement, Status, Subject

FIXTURES = Path(__file__).parent / "fixtures" / "registries"
VALID, INVALID = str(FIXTURES / "valid"), str(FIXTURES / "invalid-mixed")
# Distinctive synthetic marker. Where it is planted, it must never appear in any output.
CANARY = "CANARY9f3e"


def run(capsys, *args):
    code = main(list(args))
    out, err = capsys.readouterr()
    return code, out, err


def run_json(capsys, *args):
    code, out, err = run(capsys, *args, "--format", "json")
    doc = json.loads(out)  # the whole of stdout must be one JSON document
    jsonschema.Draft202012Validator(load_schema("validation-result")).validate(doc)
    assert doc["exit_code"] == code
    return code, doc, err


def package(path, **fields):
    return {"path": path, "method_id": None, "method_version": None, "title": None, "review_state": None,
            "has_blocking_findings": False, **fields}


@pytest.mark.parametrize("command", ["validate-packages", "list"])
def test_valid_registry(capsys, command):
    code, doc, err = run_json(capsys, command, "--root", VALID)
    assert (code, doc["outcome"], doc["command"], err) == (0, "NO_BLOCKING_FINDINGS", command, "")
    assert [p["method_id"] for p in doc["packages"]] == ["fixture.alpha", "fixture.beta"]
    assert "not a scientific review" in doc["scope"]


def test_valid_registry_text(capsys):
    code, out, err = run(capsys, "validate-packages", "--root", VALID)
    assert code == 0 and err == ""
    assert "not a scientific review" in out
    assert "Outcome: NO_BLOCKING_FINDINGS (exit 0)" in out
    assert "not evidence of scientific validity or review" in out


def test_invalid_registry(capsys):
    code, doc, _ = run_json(capsys, "validate-packages", "--root", INVALID)
    assert (code, doc["outcome"]) == (1, "BLOCKED")
    assert len(doc["packages"]) == 8
    assert doc["counts"] == {"PASS": 20, "FAIL": 7, "INCONCLUSIVE": 0, "NOT_APPLICABLE": 13, "NOT_RUN": 9, "ERROR": 0}
    code, out, _ = run(capsys, "validate-packages", "--root", INVALID)
    assert code == 1 and "FAIL  package.unique-id  dup-a [fixture.duplicate]" in out
    code, out, _ = run(capsys, "list", "--root", INVALID)
    assert code == 1 and "Run 'ecoscience validate-packages' for details." in out
    assert re.search(r"^good +fixture\.good +0\.1\.0 +DRAFT +no blocking findings$", out, re.MULTILINE)


def test_list_json_on_an_invalid_registry(capsys):
    code, doc, _ = run_json(capsys, "list", "--root", INVALID)
    assert (code, doc["outcome"], doc["command"]) == (1, "BLOCKED", "list")
    assert [p["path"] for p in doc["packages"] if not p["has_blocking_findings"]] == ["good"]


def test_empty_registry(capsys, tmp_path):
    code, doc, err = run_json(capsys, "validate-packages", "--root", str(tmp_path))
    assert (code, doc["outcome"], doc["packages"], err) == (4, "NO_PACKAGES", [], "")
    assert doc["counts"] == {"PASS": 1, "FAIL": 0, "INCONCLUSIVE": 0, "NOT_APPLICABLE": 0, "NOT_RUN": 0, "ERROR": 0}
    code, doc, _ = run_json(capsys, "list", "--root", str(tmp_path))
    assert (code, doc["outcome"], doc["packages"]) == (0, "NO_PACKAGES", [])
    code, out, _ = run(capsys, "validate-packages", "--root", str(tmp_path))
    assert code == 4 and "Outcome: NO_PACKAGES (exit 4)" in out and "nothing was validated" in out.lower()
    code, out, _ = run(capsys, "list", "--root", str(tmp_path))
    assert code == 0 and "Outcome: NO_PACKAGES (exit 0)" in out and "nothing was validated" in out.lower()


# --- invocation errors (exit 2): nothing on stdout, and no argument values repeated --------

@pytest.mark.parametrize("fmt", ["text", "json"])
def test_missing_root_is_a_usage_error(capsys, tmp_path, monkeypatch, fmt):
    monkeypatch.chdir(tmp_path)
    code, out, err = run(capsys, "validate-packages", "--root", f"{CANARY}-absent", "--format", fmt)
    assert (code, out) == (2, "")
    assert "does not exist" in err and CANARY not in err


def test_root_that_is_a_file(capsys, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / f"{CANARY}.txt").write_text("x")
    code, out, err = run(capsys, "list", "--root", f"{CANARY}.txt")
    assert (code, out) == (2, "") and "is not a directory" in err and CANARY not in err


def test_root_with_an_embedded_null_is_a_usage_error(capsys):
    code, out, err = run(capsys, "list", "--root", f"{CANARY}\0x")
    assert (code, out) == (2, "") and "is not a valid path" in err and CANARY not in err


@pytest.mark.skipif(os.name != "nt", reason="Windows rejects '<' in file names (error 123)")
def test_invalid_windows_root_name_is_a_usage_error(capsys):
    code, out, err = run(capsys, "list", "--root", f"{CANARY}<x")
    assert (code, out) == (2, "") and "is not a valid path" in err and CANARY not in err


def test_root_below_a_file_is_a_usage_error(capsys, monkeypatch):
    # POSIX raises NotADirectoryError for a path through a file (Windows raises FileNotFoundError).
    real_stat = os.stat

    def fake_stat(path, *args, **kwargs):
        if os.fspath(path) == f"{CANARY}.txt/sub":
            raise NotADirectoryError(errno.ENOTDIR, "not a directory")
        return real_stat(path, *args, **kwargs)

    monkeypatch.setattr(os, "stat", fake_stat)
    code, out, err = run(capsys, "list", "--root", f"{CANARY}.txt/sub")
    assert (code, out) == (2, "") and "does not exist" in err and CANARY not in err


def test_empty_root_value_is_a_usage_error(capsys):
    # An empty value names no directory; it is not taken to mean the current directory.
    code, out, err = run(capsys, "list", "--root", "")
    assert (code, out) == (2, "") and "does not exist" in err


@pytest.mark.parametrize("args", [[], ["frobnicate"], ["list", "--format", "xml"], ["list", "--bogus"]])
def test_bad_arguments(capsys, args):
    code, out, err = run(capsys, *args)
    assert (code, out) == (2, "") and "usage:" in err


@pytest.mark.parametrize("args, named", [
    (["list", "--format", CANARY], "--format"),
    (["validate-packages", f"--format={CANARY}"], "--format"),
    ([CANARY], "COMMAND"),
    (["list", f"--{CANARY}"], None),
    (["list", "--root", "x", CANARY], None),
    (["list", "--root"], "--root"),
])
def test_usage_errors_do_not_repeat_argument_values(capsys, args, named):
    code, out, err = run(capsys, *args)
    assert (code, out) == (2, "") and err.startswith("usage: ecoscience")
    assert CANARY not in err
    if named:
        assert named in err.splitlines()[-1]  # the error line still says which argument to fix


def test_version(capsys):
    code, out, _ = run(capsys, "--version")
    assert code == 0 and out.startswith("ecoscience ")


# --- access failures at the root (exit 4, with a report) --------------------------------

@pytest.mark.parametrize("error", [PermissionError(13, "denied"), OSError(0, "device not ready", None, 21)],
                         ids=["permission", "windows-not-ready"])
@pytest.mark.parametrize("command", ["validate-packages", "list"])
def test_root_that_cannot_be_inspected_is_unresolved(capsys, monkeypatch, tmp_path, error, command):
    root = tmp_path / "unreadable-root"
    root.mkdir()
    for name in ("stat", "scandir"):  # a real access failure stops both
        real = getattr(os, name)

        def fake(path, *args, _real=real, **kwargs):
            if os.fspath(path).endswith("unreadable-root"):
                raise error
            return _real(path, *args, **kwargs)

        monkeypatch.setattr(os, name, fake)
    code, doc, err = run_json(capsys, command, "--root", str(root))
    assert (code, doc["outcome"], doc["packages"], err) == (4, "UNRESOLVED", [], "")
    assert [(r["check_id"], r["status"]) for r in doc["results"]] == [("registry.discovery", "INCONCLUSIVE")]


# --- exit precedence, report-bearing JSON for both commands -----------------------------

@pytest.mark.parametrize("command", ["validate-packages", "list"])
def test_check_error_exits_3_with_valid_json(capsys, monkeypatch, command):
    monkeypatch.setattr(registry, "_check_references", lambda *args: 1 / 0)
    code, doc, _ = run_json(capsys, command, "--root", VALID)
    assert (code, doc["outcome"], doc["counts"]["ERROR"]) == (3, "BLOCKED", 2)


@pytest.mark.parametrize("command", ["validate-packages", "list"])
def test_error_outranks_real_mandatory_failures(capsys, monkeypatch, command):
    monkeypatch.setattr(registry, "_check_review", lambda pkg: 1 / 0)  # crashes for the 6 schema-valid packages
    code, doc, _ = run_json(capsys, command, "--root", INVALID)
    assert (code, doc["outcome"]) == (3, "BLOCKED")
    assert (doc["counts"]["FAIL"], doc["counts"]["ERROR"]) == (6, 6)
    statuses = {(r["subject"]["path"], r["check_id"]): r["status"] for r in doc["results"]}
    assert statuses[("dup-a", "package.unique-id")] == "FAIL"  # real failures are still reported


def test_unexpected_internal_error_exits_3_without_stdout(capsys, monkeypatch):
    def broken(root):
        raise RuntimeError(CANARY)

    monkeypatch.setattr(registry, "_discover", broken)
    code, out, err = run(capsys, "validate-packages", "--root", VALID, "--format", "json")
    assert (code, out) == (3, "") and "internal error (RuntimeError)" in err and CANARY not in err


def locked_subdirectory(monkeypatch, root):
    (root / "locked").mkdir()
    real_scandir = os.scandir

    def scandir(path):
        if os.fspath(path).endswith("locked"):
            raise PermissionError("denied")
        return real_scandir(path)

    monkeypatch.setattr(os, "scandir", scandir)


@pytest.mark.parametrize("command", ["validate-packages", "list"])
def test_unresolved_exits_4_with_valid_json(capsys, monkeypatch, tmp_path, command):
    locked_subdirectory(monkeypatch, tmp_path)
    code, doc, _ = run_json(capsys, command, "--root", str(tmp_path))
    assert (code, doc["outcome"]) == (4, "UNRESOLVED")


def test_real_failure_outranks_unresolved(capsys, monkeypatch, tmp_path):
    root = tmp_path / "copy"
    shutil.copytree(INVALID, root)
    locked_subdirectory(monkeypatch, root)
    code, doc, _ = run_json(capsys, "validate-packages", "--root", str(root))
    assert (code, doc["outcome"]) == (1, "BLOCKED")
    assert (doc["results"][0]["check_id"], doc["results"][0]["status"]) == ("registry.discovery", "INCONCLUSIVE")


# --- failures while producing or writing the report (exit 3) ----------------------------

@pytest.mark.parametrize("fmt, target", [("text", (cli, "_render_validation")), ("json", (Report, "to_dict"))],
                         ids=["text", "json"])
def test_rendering_failure_exits_3_without_a_report(capsys, monkeypatch, fmt, target):
    def broken(*args):
        raise RuntimeError(CANARY)

    monkeypatch.setattr(*target, broken)
    code, out, err = run(capsys, "validate-packages", "--root", VALID, "--format", fmt)
    assert (code, out) == (3, "")
    assert "internal error (RuntimeError)" in err and CANARY not in err


class FailingStream(io.StringIO):
    def __init__(self):
        super().__init__()
        self.writes = 0

    def write(self, text):
        self.writes += 1
        raise OSError(errno.EPIPE, CANARY)


@pytest.mark.parametrize("fmt", ["text", "json"])
def test_output_failure_exits_3_and_is_not_retried(capsys, monkeypatch, fmt):
    stream = FailingStream()
    monkeypatch.setattr(sys, "stdout", stream)
    code = main(["validate-packages", "--root", VALID, "--format", fmt])
    err = capsys.readouterr().err
    assert code == 3 and stream.writes == 1  # no second write to the failed stream
    assert "could not be written" in err and "incomplete" in err and CANARY not in err


# Python buffers standard output unless PYTHONUNBUFFERED or -u is given. Write failures then
# surface at different points, so the subprocess tests run in both modes.
MODES = pytest.mark.parametrize("unbuffered", [False, True], ids=["buffered", "unbuffered"])


def run_with_closed_pipe(tmp_path, args, *streams, unbuffered):
    """Run ecoscience in a subprocess with the named streams ("stdout", "stderr") on a pipe
    whose reading end is closed, so that every write to them fails. Other streams are captured."""
    read_end, write_end = os.pipe()
    os.close(read_end)
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONUNBUFFERED")}
    pipes = {name: write_end if name in streams else subprocess.PIPE for name in ("stdout", "stderr")}
    command = [sys.executable, *(["-u"] if unbuffered else []), "-m", "ecoscience", *args]
    try:
        return subprocess.run(command, text=True, cwd=tmp_path, env=env, **pipes)
    finally:
        os.close(write_end)


@MODES
def test_closed_standard_output_exits_3_cleanly(tmp_path, unbuffered):
    proc = run_with_closed_pipe(tmp_path, ["validate-packages", "--root", VALID], "stdout", unbuffered=unbuffered)
    assert proc.returncode == 3, proc.stderr
    assert "could not be written" in proc.stderr
    assert "Exception ignored" not in proc.stderr and "Traceback" not in proc.stderr


@MODES
@pytest.mark.parametrize("args", [["validate-packages", "--root", VALID], ["list", "--root", VALID, "--format", "json"],
                                  ["--version"], ["--help"]], ids=["validate-text", "list-json", "version", "help"])
def test_closed_output_and_error_streams_still_exit_3(tmp_path, args, unbuffered):
    # No message can be shown, so the exit code is the only signal left. Python's final flush
    # must not write to a failed stream again, which would turn the exit code into 120.
    assert run_with_closed_pipe(tmp_path, args, "stdout", "stderr", unbuffered=unbuffered).returncode == 3


@MODES
@pytest.mark.parametrize("args", [["list", "--root", f"{CANARY}-absent"], ["list", "--bogus"]],
                         ids=["missing-root", "bad-argument"])
def test_closed_error_stream_keeps_the_usage_exit_code(tmp_path, args, unbuffered):
    assert run_with_closed_pipe(tmp_path, args, "stderr", unbuffered=unbuffered).returncode == 2


@MODES
@pytest.mark.parametrize("args", [["--version"], ["--help"], ["list", "--help"]], ids=["version", "help", "list-help"])
def test_help_or_version_that_cannot_be_written_exits_3_cleanly(tmp_path, args, unbuffered):
    proc = run_with_closed_pipe(tmp_path, args, "stdout", unbuffered=unbuffered)
    assert proc.returncode == 3, proc.stderr
    assert "could not be written" in proc.stderr
    assert "Exception ignored" not in proc.stderr and "Traceback" not in proc.stderr


def test_usage_error_without_standard_output_keeps_exit_2(capsys, monkeypatch):
    monkeypatch.setattr(sys, "stdout", None)  # as under pythonw: usage errors never needed stdout
    assert main(["list", "--bogus"]) == 2


def test_version_without_standard_output_exits_3(capsys, monkeypatch):
    monkeypatch.setattr(sys, "stdout", None)
    assert main(["--version"]) == 3
    assert "could not be written" in capsys.readouterr().err


# --- what the text output shows ---------------------------------------------------------

def test_advisory_failure_is_shown_as_a_warning():
    result = CheckResult("fixture.advisory-check", "1", "package-validation", Subject("package", "pkg", "fixture.pkg"),
                         Status.FAIL, Requirement.ADVISORY, "Advisory criterion not met.")
    text = cli._render_validation(Report("validate-packages", [package("pkg", method_id="fixture.pkg")], [result]))
    assert "WARNING (advisory FAIL)  fixture.advisory-check  pkg [fixture.pkg]" in text
    assert "Outcome: NO_BLOCKING_FINDINGS (exit 0)" in text


def test_text_output_escapes_control_characters_from_the_filesystem():
    path = "evil\x1b[2Jdir"  # possible as a directory name on POSIX systems
    result = CheckResult("package.paths", "1", "package-validation", Subject("package", path), Status.FAIL,
                         Requirement.MANDATORY, "why", (f"{path}/x: does not exist",))
    report = Report("validate-packages", [package(path, has_blocking_findings=True)], [result])
    for text in (cli._render_validation(report), cli._render_list(report)):
        assert "\x1b" not in text
        assert "evil\\u001b[2Jdir" in text


def test_output_contains_no_absolute_paths(capsys, tmp_path):
    root = tmp_path / "copy"
    shutil.copytree(INVALID, root)
    for fmt in ("text", "json"):
        _, out, _ = run(capsys, "validate-packages", "--root", str(root), "--format", fmt)
        assert str(tmp_path) not in out and tmp_path.as_posix() not in out
        assert str(Path.cwd()) not in out
        assert not re.search(r"[A-Za-z]:[\\/]", out)


def test_untrusted_text_cannot_inject_terminal_escapes(capsys, tmp_path):
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (pkg / "method.yaml").write_text(
        'schema_version: 1\nid: "fixture.x"\nversion: "0.1.0"\ntitle: "t"\nreview_state: "DRAFT"\n'
        '"\\e[2Jevil": "x"\n', encoding="utf-8")
    code, out, _ = run(capsys, "validate-packages", "--root", str(tmp_path))
    assert code == 1
    assert "\x1b" not in out and "evil" not in out and "1 unknown field(s)" in out


HOSTILE = {  # package directory -> manifest; every canary below must stay out of all output
    "unknown-key": f'{CANARY}_key: "v"\n',
    "duplicate-key": f"{CANARY}_dup: 1\n{CANARY}_dup: 2\n",
    "tag": f'note: !{CANARY} "x"\n',
    "tag-handle": f'note: !{CANARY}!x "v"\n',
    "number-like": f"note: 0012{CANARY}\n",
    "trailing-zeros": "note: 4448.8000\n",
    "unsafe-path": f"documents:\n  methodology: '../{CANARY}.md'\n",
    "missing-path": f"documents:\n  methodology: '{CANARY}-missing.md'\n",
}
REVIEWED = ('review_state: "SCIENTIFICALLY_REVIEWED"\nreviews:\n  - kind: "scientific"\n'
            f'    reviewer: "{CANARY} reviewer (synthetic; no review occurred)"\n'
            '    date: "2026-01-15"\n    method_version: "0.1.0"\n    evidence: "review.md"\n')


def test_manifest_content_is_not_repeated_in_any_output(capsys, tmp_path, make_pkg, manifest):
    for rel, extra in HOSTILE.items():
        make_pkg(rel, manifest(id=f"fixture.{rel}", extra=extra))
    make_pkg("reviewed", manifest(id="fixture.reviewed").replace('review_state: "DRAFT"\n', REVIEWED), files=["review.md"])
    root = str(tmp_path / "registry")
    for command in ("validate-packages", "list"):
        code, out, err = run(capsys, command, "--root", root)
        assert code == 1
        code, doc, jerr = run_json(capsys, command, "--root", root)
        everything = out + err + json.dumps(doc) + jerr
        assert CANARY not in everything and "4448.8" not in everything
    review = next(r for r in doc["results"] if r["check_id"] == "package.review-state" and r["subject"]["path"] == "reviewed")
    assert (review["status"], review["requires_human_review"]) == ("PASS", True)  # the canary was really reached


def test_exception_messages_are_not_repeated(capsys, monkeypatch):
    def boom(*args):
        raise RuntimeError(CANARY)

    monkeypatch.setattr(registry, "_check_paths", boom)
    code, out, err = run(capsys, "validate-packages", "--root", VALID)
    assert code == 3 and "RuntimeError" in out and CANARY not in out + err
    code, doc, err = run_json(capsys, "validate-packages", "--root", VALID)
    assert code == 3 and CANARY not in json.dumps(doc) + err


def test_network_guard_is_active():
    import socket

    with pytest.raises(RuntimeError, match="network access attempted"):
        socket.create_connection(("192.0.2.1", 80))  # TEST-NET-1; never actually contacted


def test_module_entry_point_from_outside_the_repository(tmp_path):
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    proc = subprocess.run([sys.executable, "-m", "ecoscience", "validate-packages", "--root", VALID, "--format", "json"],
                          cwd=tmp_path, capture_output=True, text=True, env=env)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["outcome"] == "NO_BLOCKING_FINDINGS"
    default = subprocess.run([sys.executable, "-m", "ecoscience", "list"], cwd=tmp_path, capture_output=True, text=True, env=env)
    assert default.returncode == 2 and "registry root 'methods' does not exist" in default.stderr
