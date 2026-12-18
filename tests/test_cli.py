"""CLI behaviour: exit codes, clean JSON on stdout, safe text output."""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import jsonschema
import pytest

from ecoscience import registry
from ecoscience.cli import main
from ecoscience.registry import load_schema

FIXTURES = Path(__file__).parent / "fixtures" / "registries"
VALID, INVALID = str(FIXTURES / "valid"), str(FIXTURES / "invalid-mixed")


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


def test_empty_registry(capsys, tmp_path):
    code, doc, _ = run_json(capsys, "validate-packages", "--root", str(tmp_path))
    assert (code, doc["outcome"], doc["packages"]) == (0, "NO_PACKAGES", [])
    code, out, _ = run(capsys, "list", "--root", str(tmp_path))
    assert code == 0 and "Nothing was validated." in out


@pytest.mark.parametrize("fmt", ["text", "json"])
def test_missing_root_is_a_usage_error(capsys, tmp_path, fmt):
    code, out, err = run(capsys, "validate-packages", "--root", str(tmp_path / "absent"), "--format", fmt)
    assert (code, out) == (2, "")
    assert "does not exist" in err


def test_root_that_is_a_file(capsys, tmp_path):
    file = tmp_path / "file.txt"
    file.write_text("x")
    code, out, err = run(capsys, "list", "--root", str(file))
    assert (code, out) == (2, "") and "is not a directory" in err


@pytest.mark.parametrize("args", [[], ["frobnicate"], ["list", "--format", "xml"], ["list", "--bogus"]])
def test_bad_arguments(capsys, args):
    code, out, err = run(capsys, *args)
    assert (code, out) == (2, "") and "usage:" in err


def test_version(capsys):
    code, out, _ = run(capsys, "--version")
    assert code == 0 and out.startswith("ecoscience ")


def test_check_error_exits_3_with_valid_json(capsys, monkeypatch):
    monkeypatch.setattr(registry, "_check_references", lambda pkg, index: 1 / 0)
    code, doc, _ = run_json(capsys, "validate-packages", "--root", VALID)
    assert (code, doc["outcome"], doc["counts"]["ERROR"]) == (3, "BLOCKED", 2)


def test_unexpected_internal_error_exits_3_without_stdout(capsys, monkeypatch):
    def broken(root):
        raise RuntimeError("unexpected")

    monkeypatch.setattr(registry, "_discover", broken)
    code, out, err = run(capsys, "validate-packages", "--root", VALID, "--format", "json")
    assert (code, out) == (3, "") and "internal error (RuntimeError)" in err


def test_unresolved_exits_4_with_valid_json(capsys, monkeypatch, tmp_path):
    (tmp_path / "locked").mkdir()
    real_scandir = os.scandir

    def scandir(path):
        if os.fspath(path).endswith("locked"):
            raise PermissionError("denied")
        return real_scandir(path)

    monkeypatch.setattr(os, "scandir", scandir)
    code, doc, _ = run_json(capsys, "validate-packages", "--root", str(tmp_path))
    assert (code, doc["outcome"]) == (4, "UNRESOLVED")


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
    assert "\x1b" not in out and "unknown field(s): \\u001b[2Jevil" in out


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
