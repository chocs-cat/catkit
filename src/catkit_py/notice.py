"""How a command-line tool notices its new releases (docs/design.md, *Noticing
releases*): one look a day for each install, and what it found.

Nothing waits for a look. It is a process of its own, and whoever reads what is
kept next has its news: a screen once that process has ended, or the next command.

It is all kept in the tool's state folder. A file that is missing, damaged or
can't be written only means that nothing is said.

`keep` can be called once an upgrade has deleted the running copy's files. So, as
in selfupgrade, everything is imported up here, and text is always UTF-8: the
locale's codec can be a late import."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import secrets
import signal
import subprocess
import sys
import time
from dataclasses import astuple
from pathlib import Path

from catkit_py.selfupgrade import (
    NEUTRAL,
    Install,
    LookupFailed,
    Tool,
    _is_final,
    _is_newer,
    latest,
)

__all__ = ["Notices"]

EVERY_S = 24 * 3600
GIVE_UP_S = 60  # a look that hangs ends then
LATEST = "latest"  # the newest version a look, or an upgrade, found
LOOKED, SAID = "looked", "said"  # when the tool last looked, and last mentioned it


def _now() -> float:
    return time.time()


class Notices:
    """The news of `tool`'s releases, kept in `state_dir`: the tool's own state
    folder, as an absolute path, or None when it has none."""

    def __init__(self, tool: Tool, state_dir: Path | None) -> None:
        self.tool = tool
        self.state_dir = state_dir

    def news(self, install: Install) -> str | None:
        """The release newer than the running copy that an earlier look found."""
        found = self._read(install, LATEST)
        if len(found) > 50 or not _is_final(found):
            return None  # the length: Python won't read a number of any size
        return found if _is_newer(found, self.tool.version) else None

    def may_say(self, install: Install) -> bool:
        """Whether the command line may mention the news now. That takes the day's
        turn, so ask only when there is some."""
        return self._claim(install, SAID)

    def keep(self, install: Install, found: str | None) -> None:
        """Keep the newest version that `plan` found, which counts as the day's look.
        None, when it couldn't tell, changes nothing."""
        if found and self._write(install, LATEST, found):
            self._write(install, LOOKED, str(_now()))

    def look_if_due(self, install: Install) -> subprocess.Popen[bytes] | None:
        """Start the day's look, if there is one to make, without waiting for it.
        What it finds is `news` once the process has ended. None when none started."""
        if not self._claim(install, LOOKED):
            return None
        # All it needs, so that it neither imports the tool nor detects the
        # install again (DEC-6).
        facts = [astuple(self.tool), install.via, install.place, str(self.state_dir)]
        try:
            return subprocess.Popen(
                [
                    sys.executable,
                    "-P",
                    "-c",
                    "from catkit_py import notice; notice._look()",
                    json.dumps(facts),
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                # Not the user's folder, which a relative PYTHONPATH would import from.
                cwd=NEUTRAL,
                env={**os.environ, "PWD": NEUTRAL},
                start_new_session=True,  # closing the terminal doesn't end it
            )
        except (OSError, ValueError):
            return None

    def _folder(self, install: Install) -> Path:
        """Where `install`'s files are, whichever version of it asks. OSError when
        it has none, as for a folder that can't be used."""
        if install.via is None or self.state_dir is None:
            raise FileNotFoundError
        name = hashlib.sha256(f"{install.via} {install.place}".encode()).hexdigest()[:16]
        return self.state_dir / "releases" / name

    def _read(self, install: Install, name: str) -> str:
        try:
            return (self._folder(install) / name).read_text(encoding="utf-8").strip()
        except (OSError, ValueError):
            return ""

    def _write(self, install: Install, name: str, text: str) -> bool:
        """Replace a file whole; whether that worked. The temporary name is this
        writer's own: a look and a command can write at once."""
        try:
            file = self._folder(install) / name
            tmp = file.with_name(f".{name}.{secrets.token_hex(4)}.tmp")
            file.parent.mkdir(parents=True, exist_ok=True)
            try:
                tmp.write_text(f"{text}\n", encoding="utf-8")
                tmp.replace(file)
            finally:
                tmp.unlink(missing_ok=True)
        except (OSError, ValueError):
            return False
        return True

    def _due(self, install: Install, what: str) -> bool:
        try:
            last = float(self._read(install, what))
        except ValueError:
            return True
        return not 0 <= _now() - last < EVERY_S

    def _claim(self, install: Install, what: str) -> bool:
        """Take the day's turn at `what`. False when it is taken, by another process
        this moment too, or can't be noted: it would come back at every command."""
        if not self._due(install, what):
            return False
        try:
            folder = self._folder(install)
            folder.mkdir(parents=True, exist_ok=True)
            with (folder / "lock").open("wb") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self._due(install, what) and self._write(install, what, str(_now()))
        except (OSError, ValueError):
            return False


def _look() -> None:
    """The process `look_if_due` starts. The alarm ends it, whatever hangs. A look
    that fails leaves what an earlier one found."""
    signal.signal(signal.SIGALRM, signal.SIG_DFL)  # it inherits one that is ignored
    signal.alarm(GIVE_UP_S)
    names, via, place, state_dir = json.loads(sys.argv[1])
    tool, install = Tool(*names), Install(via, place=place)
    try:
        found = latest(tool, install)
    except LookupFailed:
        return
    Notices(tool, Path(state_dir))._write(install, LATEST, found)
