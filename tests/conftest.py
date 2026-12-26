"""No test reaches the network, the real home folder or a real installer."""

from __future__ import annotations

import os
import shutil
import socket
from pathlib import Path

import pytest

# What the stubs, and lines run in a shell, are made of. Not /usr/bin itself,
# which can have a real pipx.
PROGRAMS = ("basename", "cat", "chmod", "mkdir", "rm", "sh", "sleep")


@pytest.fixture(autouse=True)
def _sealed(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    top = tmp_path_factory.mktemp("machine")
    (top / "home").mkdir()
    (top / "programs").mkdir()
    for name in PROGRAMS:
        found = shutil.which(name, path=os.defpath + ":/usr/bin:/bin")
        assert found
        (top / "programs" / name).symlink_to(found)
    for name in list(os.environ):
        if name.startswith(("PIP", "UV_", "PYTHON", "XDG_", "HOMEBREW_")):
            monkeypatch.delenv(name)
    monkeypatch.setenv("HOME", str(top / "home"))
    monkeypatch.setenv("PATH", str(top / "programs"))
    monkeypatch.setenv("SHELL", "/bin/sh")

    # For the programs the tests start: nothing listens there.
    for name in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.delenv("NO_PROXY", raising=False)

    def refuse(*args: object, **kwargs: object) -> None:
        pytest.fail("a test reached for the network")

    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)


@pytest.fixture
def top(tmp_path: Path) -> Path:
    """A folder to lay installs out in, without links in its path."""
    return tmp_path.resolve()
