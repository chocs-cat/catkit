"""Noticing a tool's releases (design.md, *Noticing releases*): what is kept for
each install, and whose turn it is."""

from __future__ import annotations

import fcntl
import json
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from catkit_py import notice
from catkit_py.notice import Notices
from catkit_py.selfupgrade import Install, Tool
from tests import installs
from tests.installs import MIXED, NEW, OLD, TOOLS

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
