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


@pytest.mark.parametrize("name", ["method", "validation-result"])
def test_bundled_schemas_are_valid_draft_2020_12(name):
    schema = load_schema(name)
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    jsonschema.Draft202012Validator.check_schema(schema)


def test_schemas_have_a_single_authoritative_copy():
    assert sorted(project_files("*.schema.json")) == [
        "src/ecoscience/schemas/method.schema.json",
        "src/ecoscience/schemas/validation-result.schema.json",
    ]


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
                "ecoscience/schemas/validation-result.schema.json"} <= set(zf.namelist())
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
