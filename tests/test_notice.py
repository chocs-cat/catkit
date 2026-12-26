"""Noticing a tool's releases (design.md, *Noticing releases*): what is kept for
each install, whose turn it is, and the process that looks."""

from __future__ import annotations

import fcntl
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import IO

import pytest

from catkit_py import notice
from catkit_py.notice import Notices
from catkit_py.selfupgrade import Install, Tool
from tests import installs
from tests.installs import MIXED, NEW, OLD, TOOLS, Layout

both = pytest.mark.parametrize("tool", TOOLS, ids=["same", "mixed"])
DAY = 24 * 3600
Later = Callable[[float], None]


@pytest.fixture
def state(top: Path) -> Path:
    """A state folder that isn't there yet."""
    return top / "state/tool"


@pytest.fixture
def later(monkeypatch: pytest.MonkeyPatch) -> Later:
    """Moves a clock that otherwise stands still."""
    at = [1_000_000.0]
    monkeypatch.setattr(notice, "_now", lambda: at[0])

    def _later(seconds: float) -> None:
        at[0] += seconds

    return _later


# --- the news ---------------------------------------------------------------------


@both
def test_news_of_a_newer_release(top: Path, state: Path, tool: Tool) -> None:
    install = installs.uv_tool(tool, top).detect()
    notices = Notices(tool, state)
    assert notices.news(install) is None
    assert not state.exists()
    notices.keep(install, NEW)
    assert notices.news(install) == NEW
    notices.keep(install, None)  # it couldn't tell
    assert notices.news(install) == NEW
    upgraded = Tool(tool.command, tool.package, tool.formula, tool.module, NEW)
    assert Notices(upgraded, state).news(install) is None


@pytest.mark.parametrize("found", [OLD, "0.1.0", "99.1.0rc1", "\x1b[31m99", "9" * 5000])
def test_nothing_newer(top: Path, state: Path, found: str) -> None:
    install = installs.uv_tool(MIXED, top).detect()
    Notices(MIXED, state).keep(install, found)
    assert Notices(MIXED, state).news(install) is None


@both
def test_each_install_has_its_own(top: Path, state: Path, tool: Tool) -> None:
    notices = Notices(tool, state)
    uv, brewed = installs.uv_tool(tool, top).detect(), installs.homebrew(tool, top)
    notices.keep(uv, NEW)
    assert notices.may_say(uv)
    assert notices.news(brewed.detect()) is None
    assert notices.may_say(brewed.detect())

    notices.keep(brewed.detect(), NEW)
    upgraded = installs.homebrew(tool, top, "0.9.0").detect()
    assert notices.news(upgraded) == NEW
    assert not notices.may_say(upgraded)


def test_an_install_it_cant_upgrade(state: Path) -> None:
    install, notices = Install(None, reason="it is editable"), Notices(MIXED, state)
    notices.keep(install, NEW)
    assert notices.news(install) is None
    assert not notices.may_say(install)
    assert not state.exists()


# --- taking turns -----------------------------------------------------------------


@both
def test_one_turn_a_day(top: Path, state: Path, later: Later, tool: Tool) -> None:
    install, notices = installs.uv_tool(tool, top).detect(), Notices(tool, state)
    assert [notices.may_say(install) for _ in range(3)] == [True, False, False]
    later(DAY - 1)
    assert not notices.may_say(install)
    later(1)
    assert [notices.may_say(install) for _ in range(2)] == [True, False]
    later(-2 * DAY)  # the clock was wrong, and that turn is in the future now
    assert notices.may_say(install)


ASKS = f"""
import json, pathlib, sys
from catkit_py import notice, selfupgrade
notices = notice.Notices({installs.described(MIXED)}, pathlib.Path(sys.argv[1]))
places = [selfupgrade.Install("uv", place=str(n)) for n in range(200)]
print("ready", flush=True)
sys.stdin.readline()
print(json.dumps([notices.may_say(install) for install in places]))
"""


def test_two_processes_ask_at_once(state: Path) -> None:
    """For many installs in the same order, so that they often do."""
    asking = [
        subprocess.Popen(
            [sys.executable, "-c", ASKS, state],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        for _ in range(2)
    ]
    for process in asking:
        assert process.stdout
        assert process.stdout.readline() == "ready\n"
    for process in asking:
        assert process.stdin
        process.stdin.write("\n")
        process.stdin.flush()
    said = [json.loads(process.communicate(timeout=30)[0]) for process in asking]
    assert [a + b for a, b in zip(*said, strict=True)] == [1] * 200


def test_another_process_was_first(top: Path, state: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """It takes the turn after this one saw that it is free."""
    install, notices = installs.uv_tool(MIXED, top).detect(), Notices(MIXED, state)
    real, others = fcntl.flock, []

    def flock(lock: IO[bytes], how: int) -> None:
        monkeypatch.setattr(fcntl, "flock", real)
        others.append(notices.may_say(install))
        real(lock, how)

    monkeypatch.setattr(fcntl, "flock", flock)
    assert not notices.may_say(install)
    assert others == [True]


# --- the files --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("via", "place", "folder"),
    [
        ("homebrew", "/opt/homebrew/opt/plume", "bd2a9c1a78356cc8"),
        ("uv", "/home/zoé/.local/share/uv/tools/quartz-cli", "faa2b6ea5f978cfe"),
    ],
)
def test_where_it_is_kept(state: Path, later: Later, via: str, place: str, folder: str) -> None:
    """Released tools have files there. The values come from tack's own code, from
    before it used this module."""
    install, notices = Install(via, place=place), Notices(MIXED, state)
    notices.keep(install, NEW)
    assert notices.may_say(install)
    kept = state / "releases" / folder
    assert (kept / "latest").read_text() == f"{NEW}\n"
    assert float((kept / "looked").read_text()) == 1_000_000
    assert float((kept / "said").read_text()) == 1_000_000
    assert not list(kept.glob("*.tmp"))


def break_state(state: Path, how: str) -> None:
    """Break the files there are in `state`."""
    [kept] = (state / "releases").iterdir()
    if how == "unwritable":
        shutil.rmtree(state)
        state.write_text("")
        return
    for name in ("latest", "looked", "said"):
        if how == "damaged":
            (kept / name).write_bytes(b"\xff\x00nan")
        else:
            (kept / name).unlink()
            if how == "a folder":
                (kept / name).mkdir()


@pytest.mark.parametrize(
    ("how", "turns"),
    [("missing", 1), ("damaged", 1), ("a folder", 0), ("unwritable", 0)],
)
def test_files_it_cant_use(top: Path, state: Path, how: str, turns: int) -> None:
    """A turn that can't be noted isn't given: it would come back every time."""
    install, notices = installs.uv_tool(MIXED, top).detect(), Notices(MIXED, state)
    notices.keep(install, NEW)
    assert notices.may_say(install)
    break_state(state, how)
    assert notices.news(install) is None
    assert sum(notices.may_say(install) for _ in range(3)) == turns
    notices.keep(install, NEW)
    assert notices.news(install) == (NEW if turns else None)


def test_another_process_has_the_lock(top: Path, state: Path) -> None:
    """Then it is that one's turn, and nothing waits for it."""
    install, notices = installs.uv_tool(MIXED, top).detect(), Notices(MIXED, state)
    notices.keep(install, NEW)
    [kept] = (state / "releases").iterdir()
    with (kept / "lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert not notices.may_say(install)
    assert notices.may_say(install)


def test_a_tool_without_a_state_folder(top: Path) -> None:
    install, notices = installs.uv_tool(MIXED, top).detect(), Notices(MIXED, None)
    notices.keep(install, NEW)
    assert notices.news(install) is None
    assert not notices.may_say(install)


# --- when it looks ----------------------------------------------------------------


@pytest.fixture
def looks(monkeypatch: pytest.MonkeyPatch, top: Path) -> Iterator[list[subprocess.Popen[bytes]]]:
    """The looks that were started, with a Python that does nothing."""
    started: list[subprocess.Popen[bytes]] = []
    python = top / "python"
    python.write_text("#!/bin/sh\n")
    python.chmod(0o755)
    monkeypatch.setattr(sys, "executable", str(python))
    yield started
    for process in started:
        process.wait(30)


@both
def test_one_look_a_day(
    top: Path, state: Path, later: Later, looks: list[subprocess.Popen[bytes]], tool: Tool
) -> None:
    install, notices = installs.uv_tool(tool, top).detect(), Notices(tool, state)

    def look() -> bool:
        process = notices.look_if_due(install)
        looks.extend([process] if process else [])
        return process is not None

    assert [look(), look()] == [True, False]
    later(DAY - 1)
    assert not look()
    later(1)
    assert [look(), look()] == [True, False]
    later(DAY)
    notices.keep(install, None)  # it couldn't tell, which is no look
    notices.keep(install, NEW)
    assert not look()
    assert notices.may_say(install)  # a turn of its own


def test_no_look(top: Path, state: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """For an install that can't be upgraded, without a state folder, when the turn
    can't be noted, and when the process can't be started."""
    install = installs.uv_tool(MIXED, top).detect()
    assert Notices(MIXED, state).look_if_due(Install(None, reason="it is editable")) is None
    assert Notices(MIXED, None).look_if_due(install) is None
    (top / "file").write_text("")
    assert Notices(MIXED, top / "file").look_if_due(install) is None
    assert not state.exists()
    monkeypatch.setattr(sys, "executable", str(top / "not there"))
    assert Notices(MIXED, state).look_if_due(install) is None


# --- the process that looks -------------------------------------------------------


def answering(at: Layout, answer: str) -> None:
    """Makes the copy of catkit-py in `at` run `answer` for what the web says."""
    with (at.folder / "catkit_py/selfupgrade.py").open("a") as code:
        code.write(f"\n\ndef _fetch(tool, url):\n    {answer}\n")


@pytest.fixture
def real(top: Path, monkeypatch: pytest.MonkeyPatch) -> Layout:
    """An installed tool whose Python runs the looks."""
    at = installs.real(installs.uv_tool(MIXED, top))
    monkeypatch.setattr(sys, "executable", str(at.python))
    return at


def until(done: Callable[[], object]) -> None:
    deadline = time.monotonic() + 30
    while not done():
        assert time.monotonic() < deadline
        time.sleep(0.02)


CALLER = """
import os, pathlib, sys
from catkit_py import notice, selfupgrade
from catkit_py.selfupgrade import Install
os.environ["PYTHONPATH"] = "."
notices = notice.Notices({tool}, pathlib.Path(sys.argv[1]))
print(notices.look_if_due({install!r}).pid)
"""


def test_the_real_look(top: Path, state: Path, real: Layout) -> None:
    """Started from a cloned project whose files have the names of modules. PyPI's
    answer is held back until the program that started it has ended."""
    held = top / "held"
    os.mkfifo(held)
    answering(real, f"return open({str(held)!r}).read()")
    trace = installs.plant(top / "project", "quartz_app", "json", "signal", "catkit_py")
    (real.package / "__init__.py").write_text(f"open({str(trace)!r}, 'w')\n")
    install, notices = real.detect(), Notices(MIXED, state)

    code = CALLER.format(tool=installs.described(MIXED), install=install)
    # Its output is a pipe, which a look that had it too would keep open.
    done = subprocess.run(
        [real.python, "-P", "-c", code, state],
        cwd=top / "project",
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    assert done.stderr == ""
    assert notices.news(install) is None
    assert notices.look_if_due(install) is None  # it is the day's

    def answer() -> bool:
        try:
            fd = os.open(held, os.O_WRONLY | os.O_NONBLOCK)
        except OSError:  # the look isn't reading it yet
            return False
        os.write(fd, f'{{"releases": {{"{NEW}": [{{}}]}}}}'.encode())
        os.close(fd)
        return True

    until(answer)
    until(lambda: notices.news(install))
    assert notices.news(install) == NEW
    assert not trace.exists()


@pytest.mark.parametrize("answer", ["raise LookupFailed('no')", "raise RuntimeError('a bug')"])
def test_a_look_that_fails(
    top: Path,
    state: Path,
    real: Layout,
    later: Later,
    capfd: pytest.CaptureFixture[str],
    answer: str,
) -> None:
    """It says nothing, keeps what was found, and is the day's."""
    answering(real, f"open({str(top / 'asked')!r}, 'w').close(); {answer}")
    install, notices = real.detect(), Notices(MIXED, state)
    notices.keep(install, NEW)
    later(DAY)
    process = notices.look_if_due(install)
    assert process
    process.wait(30)
    assert (top / "asked").exists()
    assert capfd.readouterr() == ("", "")
    assert notices.news(install) == NEW
    assert notices.look_if_due(install) is None


def test_a_look_that_gets_no_answer(top: Path, state: Path, real: Layout) -> None:
    """It ends by itself, also when its caller ignores the signal that ends it."""
    os.mkfifo(top / "never")
    answering(real, f"open({str(top / 'never')!r}).read()")
    code = real.folder / "catkit_py/notice.py"
    text = code.read_text()
    assert "\nGIVE_UP_S = 60 " in text
    code.write_text(text.replace("\nGIVE_UP_S = 60 ", "\nGIVE_UP_S = 1 "))
    before = signal.signal(signal.SIGALRM, signal.SIG_IGN)
    try:
        process = Notices(MIXED, state).look_if_due(real.detect())
    finally:
        signal.signal(signal.SIGALRM, before)
    assert process
    assert process.wait(30) == -signal.SIGALRM
