# ADR 0004: Python version, environment and dependencies

- **Status:** Accepted (decision D3 in ECO-P1-001). Versions below are as actually installed.
- **Date recorded:** 2026-12-18

## Decision

- **Supported target:** `requires-python >= 3.11`.
- **Verified:** CPython **3.13.15** (python.org build, `py -3.13`) on Windows 11
  x86-64 only.
- **Python 3.11 is not verified.** A project-local 3.11 venv was created from the
  Microsoft Store CPython 3.11.9 (`py -3.11`). Its bundled pip 24.0 failed TLS
  certificate verification against PyPI, so no packages could be installed. The
  options are:
  - disable certificate verification (not done, and not recommended);
  - upgrade that pip;
  - fetch cp311 wheels with the working 3.13 pip and install them offline.

  Each would be an unapproved installation mechanism, so the empty venv was removed.
  3.11 stays a declared target until someone approves a way to test it.
- **Environment:** a project-local virtual environment, `.venv`, created with
  `py -3.13 -m venv .venv`. All commands use `.\.venv\Scripts\python.exe`
  explicitly; never bare `pip` or `pytest`, which on the development machine
  resolve to a different (Anaconda) interpreter.
- **The venv has its own `.venv\pip.ini`** (environment-local, not global)
  disabling pip's self-version check and download cache, so routine pip commands
  make no network requests.
- **Dependencies:**
  - runtime and test dependencies are declared separately in `pyproject.toml`;
  - lower bounds are the versions actually tested;
  - the exact resolved set is recorded in `requirements-dev-windows-x86_64.txt`.
    That file is a platform-specific record, not a cross-platform lock, and has no
    hashes.

| Role | Package | Version | License (from package metadata) |
| --- | --- | --- | --- |
| runtime | PyYAML | 6.0.5 | MIT |
| runtime | jsonschema | 4.26.0 | MIT |
| runtime (via jsonschema) | attrs | 26.1.0 | MIT |
| runtime (via jsonschema) | jsonschema-specifications | 2025.9.1 | MIT |
| runtime (via jsonschema) | referencing | 0.37.0 | MIT |
| runtime (via jsonschema) | rpds-py | 2026.9.1 | MIT (compiled cp313 win_amd64 wheel) |
| test | pytest | 9.2.0 | MIT |
| test (via pytest) | colorama | 0.4.6 | BSD (Windows only) |
| test (via pytest) | iniconfig | 2.3.1 | MIT |
| test (via pytest) | packaging | 26.4 | Apache-2.0 OR BSD-2-Clause |
| test (via pytest) | pluggy | 1.7.0 | MIT |
| test (via pytest) | Pygments | 2.21.0 | BSD-2-Clause |
| build | setuptools | 84.2.1 | MIT |

- **How it was installed:**
  - one install from `https://pypi.org/simple`;
  - wheels only (`--only-binary=:all:`), so no compiler and no source builds;
  - `--no-cache-dir`;
  - temporary files in a project-local `.tmp/`, removed afterwards.
- **The project itself** was installed editable, offline:
  `--no-index --no-build-isolation --no-deps -e .`.
- **After installation, the registry, CLI and tests run offline.** The wheel test
  builds with `--no-index --no-build-isolation`.

## Not chosen

- **uv:** not installed; deferred until the dependency count justifies a lockfile
  tool.
- **conda environments:** not used.
- **Hash-pinned requirements:** deferred; worth adding together with CI.
