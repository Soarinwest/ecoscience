import contextlib
import os
import socket

import pytest


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config):
    # Keep test temp directories inside the project (.tmp/ is gitignored) unless
    # --basetemp is given. pytest empties this directory at the start of each run.
    if not config.option.basetemp:
        config.option.basetemp = str(config.rootpath / ".tmp" / "pytest")


@pytest.fixture(autouse=True)
def _block_network(monkeypatch):
    """Fail any in-process network attempt. Regression guard only: it does not
    isolate subprocesses and is not proof of process-level isolation."""

    def refuse(*args, **kwargs):
        raise RuntimeError("network access attempted during tests")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


def manifest_text(id="fixture.test", version="0.1.0", review_state="DRAFT", extra=""):
    return (
        "schema_version: 1\n"
        f'id: "{id}"\n'
        f'version: "{version}"\n'
        'title: "FIXTURE test package (synthetic)"\n'
        f'review_state: "{review_state}"\n'
        f"{extra}"
    )


@pytest.fixture
def manifest():
    return manifest_text


@pytest.fixture
def root(tmp_path):
    path = tmp_path / "registry"
    path.mkdir()
    return path


@pytest.fixture
def make_pkg(root):
    """make_pkg(rel, manifest_text, files=()) writes a package under the temp registry root."""

    def make(rel, text, files=()):
        directory = root / rel
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "method.yaml").write_text(text, encoding="utf-8", newline="\n")
        for name in files:
            path = directory / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("FIXTURE: synthetic placeholder\n", encoding="utf-8")
        return directory

    return make


@pytest.fixture
def find():
    def find(report, check_id, path):
        matches = [r for r in report.results if r.check_id == check_id and r.subject.path == path]
        assert len(matches) == 1, f"expected exactly one {check_id} result for {path}, got {len(matches)}"
        return matches[0]

    return find


def symlink_or_skip(target, link, is_dir=False):
    try:
        os.symlink(target, link, target_is_directory=is_dir)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"cannot create symbolic links on this system: {exc}")


def junction_or_skip(target, link):
    if os.name != "nt":
        pytest.skip("directory junctions exist only on Windows")
    import _winapi

    _winapi.CreateJunction(str(target), str(link))


@pytest.fixture
def links():
    class Links:
        symlink = staticmethod(symlink_or_skip)
        junction = staticmethod(junction_or_skip)

    return Links


@pytest.fixture
def unreadable():
    """unreadable(path): a context in which the existing file `path` cannot be opened for
    reading. A real access failure, not a mock: an exclusive handle on Windows, mode 000
    elsewhere (skipped for the superuser, who can read anything)."""

    @contextlib.contextmanager
    def deny(path):
        if os.name == "nt":
            import _winapi

            handle = _winapi.CreateFile(str(path), _winapi.GENERIC_READ, 0, _winapi.NULL,
                                        _winapi.OPEN_EXISTING, 0, _winapi.NULL)
            try:
                yield
            finally:
                _winapi.CloseHandle(handle)
        else:
            if os.geteuid() == 0:
                pytest.skip("the superuser can read any file")
            mode = path.stat().st_mode
            path.chmod(0)
            try:
                yield
            finally:
                path.chmod(mode)

    return deny
