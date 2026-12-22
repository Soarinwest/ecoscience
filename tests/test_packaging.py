"""Packaging: schemas ship inside the package and resolve the same way from a built wheel."""

import fnmatch
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import jsonschema
import pytest

from ecoscience import registry
from ecoscience.registry import load_schema

REPO = Path(__file__).resolve().parent.parent
FIXTURES = REPO / "tests" / "fixtures" / "registries"
SKIP_DIRS = {"build", "dist", "__pycache__"}


def project_files(pattern):
    for dirpath, dirnames, filenames in os.walk(REPO):
        dirnames[:] = [d for d in dirnames
                       if not d.startswith(".") and d not in SKIP_DIRS and not d.endswith(".egg-info")]
        for name in fnmatch.filter(filenames, pattern):
            yield Path(dirpath, name).relative_to(REPO).as_posix()


@pytest.mark.parametrize("name", ["method", "validation-result", "remeasurement-pairing-contract"])
def test_bundled_schemas_are_valid_draft_2020_12(name):
    schema = load_schema(name)
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    jsonschema.Draft202012Validator.check_schema(schema)


# The forest review pilot's own formats, allowed outside the core for that experimental pilot only by the exception
# authorized in ECO-AG-001A. pilots/forest-review/README.md records its scope and when it ends. They are never packaged.
PILOT_SCHEMAS = {
    "pilots/forest-review/schemas/case.schema.json",
    "pilots/forest-review/schemas/profile.schema.json",
    "pilots/forest-review/schemas/response.schema.json",
}


def test_schemas_have_a_single_authoritative_copy():
    core = [
        "src/ecoscience/schemas/method.schema.json",
        "src/ecoscience/schemas/remeasurement-pairing-contract.schema.json",
        "src/ecoscience/schemas/validation-result.schema.json",
    ]
    assert sorted(project_files("*.schema.json")) == sorted(set(core) | PILOT_SCHEMAS)


def test_readme_lists_every_package_check():
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    missing = [check_id for check_id in registry.CHECKS if f"`{check_id}`" not in readme]
    assert missing == []


def test_wheel_ships_schemas_and_works_outside_the_repository(tmp_path):
    pytest.importorskip("setuptools")
    source = tmp_path / "source"
    shutil.copytree(REPO / "src" / "ecoscience", source / "src" / "ecoscience",
                    ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("pyproject.toml", "README.md"):
        shutil.copy2(REPO / name, source / name)
    dist = tmp_path / "dist"
    env = {**os.environ, "PIP_NO_INDEX": "1", "PIP_NO_CACHE_DIR": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1",
           "TMP": str(tmp_path), "TEMP": str(tmp_path)}
    build = subprocess.run(
        [sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-build-isolation", "--no-index",
         "-w", str(dist), str(source)],
        cwd=tmp_path, env=env, capture_output=True, text=True,
    )
    assert build.returncode == 0, build.stdout + build.stderr
    [wheel] = dist.glob("ecoscience-*.whl")
    with zipfile.ZipFile(wheel) as zf:
        assert {"ecoscience/schemas/method.schema.json",
                "ecoscience/schemas/validation-result.schema.json",
                "ecoscience/schemas/remeasurement-pairing-contract.schema.json",
                "ecoscience/pairing/__init__.py"} <= set(zf.namelist())
        zf.extractall(tmp_path / "site")

    # Run the CLI from the extracted wheel, from a directory outside the repository.
    code = (
        "import sys; sys.path.insert(0, sys.argv[1]); import ecoscience; "
        "assert ecoscience.__file__.startswith(sys.argv[1]), ecoscience.__file__; "
        "from ecoscience.cli import main; "
        "raise SystemExit(main(['validate-packages', '--root', sys.argv[2], '--format', 'json']))"
    )
    proc = subprocess.run([sys.executable, "-I", "-c", code, str(tmp_path / "site"), str(FIXTURES / "valid")],
                          cwd=tmp_path, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["outcome"] == "NO_BLOCKING_FINDINGS"

    # The pair audit from the extracted wheel, on the offline example's synthetic cases: its contract schema must
    # resolve inside the wheel too.
    demo = (
        "import runpy, sys; sys.path.insert(0, sys.argv[1]); import ecoscience.pairing as pairing; "
        "assert pairing.__file__.startswith(sys.argv[1]), pairing.__file__; "
        "runpy.run_path(sys.argv[2], run_name='__main__')"
    )
    proc = subprocess.run([sys.executable, "-I", "-c", demo, str(tmp_path / "site"),
                           str(REPO / "examples" / "pair_audit_demo.py")], cwd=tmp_path, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert "B01: NO_BLOCKING_FINDINGS, exit 0\n  checks: PASS 17, NOT_APPLICABLE 2\n" in proc.stdout
