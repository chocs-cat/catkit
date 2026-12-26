"""Running the upgrade, and starting the new copy (design.md, *Upgrading* and
*Restarting*), with stub installers that change what the installed copy says."""

from __future__ import annotations

import dataclasses
import json
import os
import select
import signal
import subprocess
import sys
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

from catkit_py.selfupgrade import (
    UpgradeResult,
    ctrl_c_noted,
    forget_typing,
    plan,
    restart_command,
    run,
)
from tests import installs
from tests.conftest import Web
from tests.installs import MIXED, NEW, OLD, ROUTES, SAME, TOOLS, Layout, Machine

both = pytest.mark.parametrize("tool", TOOLS, ids=["same", "mixed"])


@pytest.fixture
def uv(machine: Machine, web: Web) -> Layout:
    return machine.install("uv", MIXED)


def upgrade(at: Layout) -> UpgradeResult:
    install = at.detect()
    return run(at.tool, install, plan(at.tool, install))


# --- what comes of it -------------------------------------------------------------


@pytest.mark.parametrize(
    ("route", "tool", "runs"),
    [
        ("homebrew", SAME, ["brew update", "brew upgrade acme/tap/plume"]),
        ("homebrew", MIXED, ["brew update", "brew upgrade acme-labs/tools/quartzite"]),
        ("uv", SAME, ["uv tool upgrade plume"]),
        ("uv", MIXED, ["uv tool upgrade quartz-cli"]),
        ("pipx", SAME, ["pipx upgrade plume"]),
        ("pipx", MIXED, ["pipx upgrade quartz-cli"]),
        ("pip", SAME, ["python -P -m pip install --upgrade --no-user plume"]),
        ("pip", MIXED, ["python -P -m pip install --upgrade --no-user quartz-cli"]),
    ],
)
def test_it_upgrades(
    machine: Machine, web: Web, route: str, tool: installs.Tool, runs: list[str]
) -> None:
    at = machine.install(route, tool)
    assert dataclasses.asdict(upgrade(at)) == {
        "action": "upgraded",
        "commands": [list(argv) for argv in at.detect().commands],
        "before": OLD,
        "after": NEW,
        "latest": NEW,
        "via": route,
        "error": "",
    }
    assert machine.runs == runs
    assert machine.folders == {"/"}


@pytest.mark.parametrize(
    ("then", "code", "after", "error"),
    [
        ("", 3, OLD, "uv tool upgrade quartz-cli exited with status 3"),
        ("", 0, OLD, "may be pinned"),  # as uv does for a pinned install
        ('rm "{command}"', 0, None, "doesn't say its version"),
        ('echo "#!/bin/sh" > "{command}"', 0, None, "doesn't say its version"),
    ],
    ids=["fails", "pinned", "gone", "silent"],
)
def test_it_doesnt_upgrade(
    machine: Machine, uv: Layout, then: str, code: int, after: str | None, error: str
) -> None:
    machine.installer(machine.path / "uv", then.format(command=uv.command), code)
    result = upgrade(uv)
    assert (result.action, result.before, result.after) == ("failed", OLD, after)
    assert error in result.error


def test_a_command_that_fails_is_the_last(machine: Machine, web: Web) -> None:
    at = machine.install("homebrew", MIXED)
    machine.installer(machine.path / "brew", code=1)
    assert "brew update exited with status 1" in upgrade(at).error
    assert machine.runs == ["brew update"]


def test_the_installer_goes_missing(machine: Machine, uv: Layout) -> None:
    install = uv.detect()
    planned = plan(MIXED, install)
    (machine.path / "uv").unlink()
    result = run(MIXED, install, planned)
    assert (result.action, result.after) == ("failed", OLD)
    assert "couldn't run uv tool upgrade" in result.error


def test_only_a_plan_is_run(machine: Machine, web: Web, uv: Layout) -> None:
    web.release(OLD)
    assert upgrade(uv).action == "current"
    web.say(OSError())
    assert upgrade(uv).action == "failed"
    assert machine.runs == []


# --- the terminal -----------------------------------------------------------------


def test_the_installer_has_the_terminals_input(machine: Machine, uv: Layout) -> None:
    machine.installer(machine.path / "uv", f'[ -t 0 ] && read v; echo "$v" > "{machine.version}"')
    terminal, stdin = os.openpty()
    saved = os.dup(0)
    try:
        os.dup2(stdin, 0)
        os.write(terminal, f"{NEW}\n".encode())
        assert upgrade(uv).after == NEW
    finally:
        os.dup2(saved, 0)
        for fd in (saved, stdin, terminal):
            os.close(fd)


def test_output(uv: Layout, top: Path, capfd: pytest.CaptureFixture[str]) -> None:
    """The tool's own, a file or a descriptor."""
    install = uv.detect()
    planned = plan(MIXED, install)
    run(MIXED, install, planned)
    assert capfd.readouterr() == ("installer output\n", "installer errors\n")
    with (top / "file").open("w") as f, (top / "descriptor").open("w") as d:
        run(MIXED, install, planned, output=f)
        run(MIXED, install, planned, output=d.fileno())
    for name in ("file", "descriptor"):
        assert (top / name).read_text() == "installer output\ninstaller errors\n"
    assert capfd.readouterr() == ("", "")


def test_typing_is_forgotten(monkeypatch: pytest.MonkeyPatch) -> None:
    terminal, stdin = os.openpty()
    try:
        with open(stdin, closefd=False) as f:
            monkeypatch.setattr(sys, "stdin", f)
            os.write(terminal, b"yes\n")
            assert select.select([stdin], [], [], 10)[0]
            forget_typing()
            assert not select.select([stdin], [], [], 0)[0]
        monkeypatch.setattr(sys, "stdin", None)
        forget_typing()  # with no terminal, nothing
    finally:
        os.close(stdin)
        os.close(terminal)


@pytest.mark.parametrize("route", ["pip", "pipx"])
def test_code_in_the_users_folder_isnt_imported(machine: Machine, web: Web, route: str) -> None:
    trace = installs.plant(Path.cwd(), "pip", "quartz_app", "json")
    result = upgrade(machine.install_real(route, MIXED))
    assert (result.action, result.after, result.error) == ("upgraded", NEW, "")
    assert not trace.exists()


# --- Ctrl-C -----------------------------------------------------------------------

INTERRUPTED = f"""
import dataclasses, json, os, signal, sys
from catkit_py import selfupgrade
# A shell ignores it in what it runs in the background, such as these tests.
signal.signal(signal.SIGINT, signal.default_int_handler)
os.environ["GROUP"] = str(os.getpgrp())  # what Ctrl-C reaches
install = selfupgrade.Install("uv", ask=(sys.argv[1],))
commands = [["stub", "first"], ["stub", "last"]]
planned = selfupgrade.UpgradeResult("planned", commands, {OLD!r}, None, {NEW!r}, "uv")
result = selfupgrade.run({installs.described(MIXED)}, install, planned)
print(json.dumps(dataclasses.asdict(result)))
"""


@pytest.mark.parametrize(
    ("then", "action", "after", "error", "runs"),
    [
        # It dies of it: the command left isn't started.
        ("kill -INT -$GROUP; exec sleep 30", "failed", OLD, "stub first was interrupted", 1),
        # It finishes anyway, and the command left still isn't started.
        ("trap : INT; kill -INT -$GROUP; {new}", "failed", NEW, "interrupted before stub last", 1),
        # The same as the last command: the upgrade is as good as any.
        (
            '[ "$1" = first ] && exit; trap : INT; kill -INT -$GROUP; {new}',
            "upgraded",
            NEW,
            "",
            2,
        ),
        (
            '[ "$1" = first ] && exit; kill -INT -$GROUP; exec sleep 30',
            "failed",
            OLD,
            "stub last was interrupted",
            2,
        ),
    ],
    ids=["dies-first", "finishes-first", "finishes-last", "dies-last"],
)
def test_ctrl_c(
    machine: Machine, then: str, action: str, after: str, error: str, runs: int
) -> None:
    """In a process group of its own, which the stubs interrupt as the terminal
    would. `ended` is written only by an installer that ended by itself."""
    machine.version.write_text(OLD)
    then = then.format(new=machine.sets_new) + f'\necho > "{machine.top}/ended"'
    machine.installer(machine.path / "stub", then)
    # Ctrl-C is often pressed again, which must not lose the answer.
    machine.script(machine.top / "says", f"kill -INT -$GROUP\n{machine.says(MIXED)}")
    done = subprocess.run(
        [sys.executable, "-c", INTERRUPTED, machine.top / "says"],
        stdout=subprocess.PIPE,
        text=True,
        check=True,
        start_new_session=True,
        timeout=30,
    )
    result = json.loads(done.stdout.splitlines()[-1])
    assert (result["action"], result["after"]) == (action, after)
    assert result["error"] == (f"{error}; qz {after} is installed now" if error else "")
    assert len(machine.runs) == runs
    assert (machine.top / "ended").exists() == ("trap" in then)


@pytest.fixture
def _interruptible() -> Iterator[None]:
    """As in a terminal's foreground, wherever the tests run."""
    before = signal.signal(signal.SIGINT, signal.default_int_handler)
    yield
    signal.signal(signal.SIGINT, before)


@pytest.mark.usefixtures("_interruptible")
def test_ctrl_c_around_more_than_the_installer(machine: Machine, uv: Layout) -> None:
    """Pressed before `run`, it keeps the installer from starting."""
    with ctrl_c_noted() as pressed:
        assert not pressed
        signal.raise_signal(signal.SIGINT)
        result = upgrade(uv)
        assert pressed
    assert "interrupted before uv tool upgrade" in result.error
    assert machine.runs == []
    with pytest.raises(KeyboardInterrupt):
        signal.raise_signal(signal.SIGINT)


def test_outside_the_main_thread(uv: Layout) -> None:
    results: list[UpgradeResult] = []
    thread = threading.Thread(target=lambda: results.append(upgrade(uv)))
    thread.start()
    thread.join()
    assert [r.action for r in results] == ["upgraded"]


# --- restarting -------------------------------------------------------------------


@pytest.mark.parametrize("route", ROUTES)
def test_restarting(
    machine: Machine, web: Web, monkeypatch: pytest.MonkeyPatch, route: str
) -> None:
    at = machine.install(route, MIXED)
    install = at.detect()
    after = upgrade(at).after
    own = list(install.ask[:-1])
    # By the name it was started by, when that is the new copy now.
    link = machine.top / "links/qz"
    link.parent.mkdir()
    machine.script(link, machine.says(MIXED))
    assert restart_command(install, [str(link)], after) == [str(link)]
    monkeypatch.chdir(machine.top)
    assert restart_command(install, ["links/qz"], after) == [str(link)]
    monkeypatch.setenv("PATH", str(link.parent), prepend=":")
    assert restart_command(install, ["qz"], after) == ["qz"]
    # An old copy, one that is gone, and an upgrade that doesn't say its version.
    machine.script(link, f"echo qz {OLD}")
    assert restart_command(install, [str(link)], after) == own
    link.unlink()
    assert restart_command(install, [str(link)], after) == own
    assert restart_command(install, own, None) == own


def test_restarting_a_python_m_start(machine: Machine, web: Web) -> None:
    trace = installs.plant(Path.cwd(), "quartz_app")
    at = machine.install_real("pip", MIXED)
    after = upgrade(at).after
    again = restart_command(at.detect(), [str(at.python), "-m", "quartz_app"], after)
    assert again == [str(at.python), "-P", "-m", "quartz_app"]
    assert restart_command(at.detect(), again, after) == again
    out = subprocess.run(again, capture_output=True, text=True, check=True).stdout
    assert out.split() == ["qz", NEW]
    assert not trace.exists()


# --- an upgrade that deletes the running copy -------------------------------------

DELETED = """
import dataclasses, io, json, pathlib, sys, urllib.request
from catkit_py import notice, selfupgrade
from tool_facts import tool, formula
urllib.request.urlopen = lambda request, timeout: io.BytesIO(formula)

install = selfupgrade.detect(tool)
planned = selfupgrade.plan(tool, install)
imported = []
sys.addaudithook(lambda event, args: event == "import" and imported.append(args[0]))
result = selfupgrade.run(tool, install, planned, output=2)
restart = selfupgrade.restart_command(install, [sys.executable, "-m", tool.module], result.after)
selfupgrade.forget_typing()
selfupgrade.by_hand(install)
notices = notice.Notices(tool, pathlib.Path(sys.argv[1]))
notices.keep(install, result.latest)
kept = [notices.news(install), notices.may_say(install)]
notice.Notices(tool, pathlib.Path("/dev/null")).keep(install, result.latest)
# The ones that fail take other paths.
newer = dataclasses.replace(planned, before=result.after)
again = selfupgrade.run(tool, install, newer, output=2)
missing = dataclasses.replace(planned, commands=[["not-there"]])
gone = selfupgrade.run(tool, install, missing)
seen = list(imported)
print(json.dumps([dataclasses.asdict(result), restart, again.error, gone.error, kept, seen]))
"""


def test_homebrew_deletes_the_running_copy(machine: Machine) -> None:
    """A real copy in a keg, run by the keg's Python. The upgrade deletes the keg,
    as `brew upgrade` does, and the process that runs on imports nothing."""
    at = installs.real(machine.install("homebrew", MIXED))
    formula = installs.formula(installs.sdist(MIXED, NEW)).encode()
    (at.folder / "tool_facts.py").write_text(
        "from catkit_py import selfupgrade\n"
        f"tool = {installs.described(MIXED)}\nformula = {formula!r}\n"
    )
    keg = at.prefix.parent
    machine.installer(
        machine.path / "brew", f'[ "$1" = update ] || {{ rm -r "{keg}" && {machine.sets_new}; }}'
    )
    done = subprocess.run(
        [at.python, "-P", "-c", DELETED, machine.top / "state"],
        stdout=subprocess.PIPE,
        text=True,
        check=True,
    )
    result, restart, again, gone, kept, imported = json.loads(done.stdout)
    assert (result["action"], result["after"], result["error"]) == ("upgraded", NEW, "")
    assert restart == [str(machine.top / "opt/quartzite/bin/qz")]
    assert "still 99.1.0" in again
    assert "couldn't run not-there" in gone
    assert kept == [NEW, True]
    assert imported == []
    assert not keg.exists()
