"""No test reaches the network, the real home folder or a real installer."""

from __future__ import annotations

import io
import json
import os
import shutil
import socket
import urllib.request
from importlib import metadata
from pathlib import Path

import pytest

from tests.installs import MIXED, NEW, OLD, SAME, Machine, formula, sdist

# What the stubs, and lines run in a shell, are made of. Not /usr/bin itself,
# which can have a real pipx.
PROGRAMS = ("basename", "cat", "chmod", "env", "mkdir", "rm", "sh", "sleep")


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    # One of CI's jobs is there to run on the lowest supported one.
    terminalreporter.write_line(f"Tested on Textual {metadata.version('textual')}")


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
    monkeypatch.delenv("NO_COLOR", raising=False)  # Textual would draw in greys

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


@pytest.fixture
def machine(top: Path, monkeypatch: pytest.MonkeyPatch) -> Machine:
    """Stub installers, run from a project's folder."""
    m = Machine(top / "machine")
    m.path.mkdir(parents=True)
    monkeypatch.setenv("PATH", f"{m.path}:{os.environ['PATH']}")
    (top / "project").mkdir()
    monkeypatch.chdir(top / "project")
    return m


class Web:
    """What the formulas' and PyPI's addresses answer."""

    def __init__(self) -> None:
        self.answers: dict[str, str | bytes | Exception] = {}
        self.asked: list[urllib.request.Request] = []
        self.release(NEW)

    def release(self, version: str) -> None:
        file = {"requires_python": ">=3.11", "yanked": False}
        releases = json.dumps({"releases": {OLD: [file], version: [file]}})
        raw = "https://raw.githubusercontent.com"
        self.answers = {
            "https://pypi.org/pypi/plume/json": releases,
            "https://pypi.org/pypi/quartz-cli/json": releases,
            f"{raw}/acme/homebrew-tap/HEAD/Formula/plume.rb": formula(sdist(SAME, version)),
            f"{raw}/acme-labs/homebrew-tools/HEAD/Formula/quartzite.rb": formula(
                sdist(MIXED, version)
            ),
        }

    def say(self, answer: str | bytes | Exception) -> None:
        self.answers = dict.fromkeys(self.answers, answer)

    def urlopen(self, request: urllib.request.Request, timeout: float) -> io.BytesIO:
        self.asked.append(request)
        answer = self.answers[request.full_url]
        if isinstance(answer, Exception):
            raise answer
        return io.BytesIO(answer.encode() if isinstance(answer, str) else answer)


@pytest.fixture
def web(monkeypatch: pytest.MonkeyPatch) -> Web:
    """NEW is out, unless a test says otherwise."""
    web = Web()
    monkeypatch.setattr(urllib.request, "urlopen", web.urlopen)
    return web
