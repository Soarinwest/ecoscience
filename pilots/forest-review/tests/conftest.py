"""Test setup for the forest review pilot: import path, an in-project temp directory and the network block."""

import socket
import sys
from pathlib import Path

import pytest

PILOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PILOT))


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config):
    # Keep temp directories inside the project (.tmp/ is git-ignored), apart from the main suite's.
    if not config.option.basetemp:
        config.option.basetemp = str(PILOT.parents[1] / ".tmp" / "pytest-forest-review")


def block_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise RuntimeError("network access attempted during tests")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


@pytest.fixture(autouse=True)
def _block_network(monkeypatch):
    """Fail any in-process network attempt. A regression guard only: it does not isolate subprocesses."""
    block_network(monkeypatch)


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    """One offline demonstration run, shared by the tests of a module."""
    import review

    out = tmp_path_factory.mktemp("demo") / "out"
    with pytest.MonkeyPatch.context() as mp:
        block_network(mp)
        assert review.main(["demo", "--out", str(out)]) == 0
    return out
