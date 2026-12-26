"""The newest version an install can get, and what upgrading it would do
(design.md, *The newest version* and *Upgrading*)."""

from __future__ import annotations

import dataclasses
import http.client
import itertools
import json
import shutil
import subprocess
import urllib.error
from email.message import Message
from pathlib import Path

import pytest

from catkit_py import selfupgrade
from catkit_py.selfupgrade import Install, LookupFailed, Tool, by_hand, latest, plan
from tests import installs
from tests.conftest import Web
from tests.installs import MIXED, NEW, OLD, ROUTES, SAME, TOOLS, Machine

both = pytest.mark.parametrize("tool", TOOLS, ids=["same", "mixed"])
PIP, BREW = Install("pip"), Install("homebrew")


# --- the newest version -----------------------------------------------------------


@both
@pytest.mark.parametrize("via", ROUTES)
def test_where_each_route_looks(web: Web, via: str, tool: Tool) -> None:
    """The addresses are `web`'s; any other fails. The agent is all we send."""
    assert latest(tool, Install(via)) == NEW
    [request] = web.asked
    assert request.header_items() == [("User-agent", f"{tool.command}/{OLD}")]
    assert request.data is None


def releases(**files: object) -> str:
    return json.dumps({"releases": {k.lstrip("v").replace("_", "."): v for k, v in files.items()}})


def test_the_newest_on_pypi(web: Web) -> None:
    ok = {"requires_python": ">=3.11", "yanked": False}
    yanked, too_new = {**ok, "yanked": True}, {**ok, "requires_python": ">=3.99"}
    answer = releases(
        v0_9_0=[ok],
        v0_18_0=[yanked, ok],
        v0_17_2=[ok],
        v0_19_0=[yanked],
        v0_20_0=[too_new],
        v0_21_0=[{"requires_python": "a newer one"}],
        v0_22_0rc1=[ok],
        v0_23_0_dev1=[ok],
        v0_24_0=[],
        v0_25_0=[yanked, too_new],
    )
    web.say(answer)
    assert latest(SAME, PIP) == "0.18.0"


@pytest.mark.parametrize(
    ("install", "answer"),
    [
        (PIP, "<html>"),
        (PIP, "[]"),
        (PIP, "{}"),
        (PIP, '{"releases": {"1.0": 3}}'),
        (PIP, '{"releases": {"1.0": "x"}}'),
        (PIP, '{"releases": {}}'),
        (PIP, b"\xff"),
        (PIP, OSError("no route")),
        (PIP, http.client.IncompleteRead(b"")),
        (PIP, urllib.error.HTTPError("", 503, "", Message(), None)),
        (BREW, "<html>rate limited</html>"),
        (BREW, installs.formula("plume-1.0.0rc1")),
        (BREW, installs.formula("plume-extras-1.0.0")),
        (BREW, installs.formula("other-1.0.0")),
        (Install(None, reason="it is editable"), ""),
    ],
)
def test_it_cant_tell(web: Web, install: Install, answer: str | bytes | Exception) -> None:
    web.say(answer)
    with pytest.raises(LookupFailed, match=r"\w"):
        latest(SAME, install)


def test_the_sdists_older_spelling(web: Web) -> None:
    web.say(installs.formula("Quartz-CLI-1.2.3"))
    assert latest(MIXED, BREW) == "1.2.3"


@pytest.mark.parametrize(
    ("requires", "ok"),
    [
        (None, True),
        ("", True),
        (">=3.11, <4", True),
        (">3.12", True),  # 3.12.4 is newer than 3.12
        (">3.12.4", False),
        ("<3.12", False),
        ("<=3.12", False),
        ("~=3.11", True),
        ("~=3.11.2", False),
        ("==3.12.*", True),
        ("!=3.12.*", False),
        ("!=3.12.4", False),
        ("==3.12", False),
        (">=3.11,!=3.12.1", True),
        ("===3.12.4", False),
        (">=3.x", False),
        (">=3.11.*", False),
        (3, False),
    ],
)
def test_requires_python(requires: object, ok: bool) -> None:
    assert selfupgrade._python_ok(requires, (3, 12, 4)) is ok


def test_version_order() -> None:
    ordered = ["0.9.0", "0.18.0.dev1", "0.18.0", "0.18.0.post1", "0.18.1", "0.18.10", "1.0"]
    pairs = list(itertools.pairwise(ordered))
    assert all(selfupgrade._is_newer(b, a) for a, b in pairs)
    assert not any(selfupgrade._is_newer(a, b) for a, b in pairs)
    assert not selfupgrade._is_newer("1.0.0", "1.0")


# --- the plan ---------------------------------------------------------------------


@both
@pytest.mark.parametrize("route", ROUTES)
def test_planned(machine: Machine, web: Web, route: str, tool: Tool) -> None:
    install = machine.install(route, tool).detect()
    assert dataclasses.asdict(plan(tool, install)) == {
        "action": "planned",
        "commands": [list(argv) for argv in install.commands],
        "before": OLD,
        "after": None,
        "latest": NEW,
        "via": route,
        "error": "",
    }
    assert machine.runs == []


@pytest.mark.parametrize("newest", [OLD, "0.1.0"])
def test_nothing_newer(machine: Machine, web: Web, newest: str) -> None:
    """Homebrew's formula can be older than the running copy."""
    web.release(newest)
    result = plan(MIXED, machine.install("homebrew", MIXED).detect())
    assert (result.action, result.commands, result.error) == ("current", [], "")
    assert (result.before, result.after, result.latest) == (OLD, OLD, newest)
    assert machine.runs == []


def test_something_else_upgraded_the_install_already(machine: Machine, web: Web) -> None:
    """While this older copy ran (DEC-2)."""
    install = machine.install("uv", MIXED).detect()
    machine.version.write_text(NEW)
    result = plan(MIXED, install)
    assert (result.action, result.commands) == ("current", [])
    assert (result.before, result.after, result.latest) == (NEW, NEW, NEW)
    machine.version.write_text("98.0.0")  # but not to the newest
    result = plan(MIXED, install)
    assert (result.action, result.before, result.after) == ("planned", "98.0.0", None)
    assert machine.runs == []


def test_the_look_fails(machine: Machine, web: Web) -> None:
    web.say(OSError())
    install = machine.install("uv", MIXED).detect()
    result = plan(MIXED, install)
    assert (result.action, result.latest, result.via) == ("failed", None, "uv")
    assert "couldn't reach pypi.org" in result.error
    assert result.error.endswith(by_hand(install))
    assert machine.runs == []


def test_the_installer_is_missing(machine: Machine, web: Web) -> None:
    install = machine.install("uv", MIXED).detect()
    (machine.path / "uv").unlink()
    result = plan(MIXED, install)
    assert (result.action, result.before, result.after) == ("failed", OLD, OLD)
    assert "uv isn't on PATH" in result.error


def test_an_install_it_cant_upgrade(top: Path, web: Web) -> None:
    result = plan(MIXED, installs.environment(MIXED, top / "env", "debian").detect())
    assert (result.action, result.commands, result.via) == ("unsupported", [], None)
    assert (result.before, result.after) == (OLD, OLD)
    assert "debian" in result.error
    assert web.asked == []


# --- by hand ----------------------------------------------------------------------

FISH = shutil.which("fish")


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize(
    "shell",
    ["sh", pytest.param("fish", marks=pytest.mark.skipif(not FISH, reason="there is no fish"))],
)
def test_the_line_to_run_by_hand(
    top: Path, monkeypatch: pytest.MonkeyPatch, route: str, shell: str
) -> None:
    """From a project's folder with modules planted in it, for an install whose
    path needs quoting. pip and pipx really import: pipx up to 1.8 runs
    `python -m pip`, and on Python 3.10 PYTHONSAFEPATH means nothing."""
    machine = Machine(top / "it's a \\ \"$HOME\" 'path")
    at = machine.install(route, MIXED)
    install = at.detect()
    upgrades = f"open({str(machine.version)!r}, 'w').write({NEW!r})\n"
    if route in ("pip", "pipx"):
        installs.real(at)
        (at.folder / "pip.py").write_text(upgrades)
    if route == "pipx":
        runs_pip = 'unset PYTHONSAFEPATH\n"$PIPX_HOME/venvs/quartz-cli/bin/python" -m pip install'
        machine.installer(machine.path / "pipx", f"{runs_pip} || exit 1")
    if route == "uv":
        uses = f'echo {NEW} > "$UV_TOOL_BIN_DIR/../version"'
        (machine.top / "bin").mkdir()
        machine.installer(machine.path / "uv", uses)
    project = top / "project"
    for planted in ("pip", "quartz_app", "json"):
        (project / planted).mkdir(parents=True)
        for file in ("__init__.py", "__main__.py"):
            (project / planted / file).write_text(f"open({str(top / 'trace')!r}, 'w')\n")
    program = FISH if shell == "fish" else "/bin/sh"
    assert program
    monkeypatch.setenv("SHELL", f"/usr/bin/{shell}")
    monkeypatch.setenv("PATH", str(machine.path), prepend=":")
    line = by_hand(install)
    assert line.startswith("sh -c '" if shell == "fish" else "(cd / && ")
    subprocess.run([program, "-c", line], cwd=project, check=True)
    assert machine.version.read_text().strip() == NEW
    assert not (top / "trace").exists()
    if route != "pip":
        assert machine.folders == {"/"}


def test_one_command_by_hand() -> None:
    install = Install("homebrew", commands=(("brew", "update"), ("brew", "upgrade", "a b")))
    assert by_hand(install) == "(cd / && brew update && brew upgrade 'a b')"
    assert by_hand(install, install.commands[0]) == "(cd / && brew update)"
    assert by_hand(Install(None, reason="it is editable")) == ""
