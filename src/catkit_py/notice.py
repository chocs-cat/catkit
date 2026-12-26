"""How a command-line tool notices its new releases (docs/design.md, *Noticing
releases*): what an earlier look found for each install, and whose turn it is to
look or to mention it, once a day.

It is all kept in the tool's state folder. A file that is missing, damaged or
can't be written only means that nothing is said.

`keep` can be called once an upgrade has deleted the running copy's files. So, as
in selfupgrade, everything is imported up here, and text is always UTF-8: the
locale's codec can be a late import."""

from __future__ import annotations

import fcntl
import hashlib
import secrets
import time
from pathlib import Path

from catkit_py.selfupgrade import Install, Tool, _is_final, _is_newer

__all__ = ["Notices"]

EVERY_S = 24 * 3600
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

    def keep(self, install: Install, latest: str | None) -> None:
        """Keep the `latest` that `plan` found, which counts as the day's look.
        None, when it couldn't tell, changes nothing."""
        if latest and self._write(install, LATEST, latest):
            self._write(install, LOOKED, str(_now()))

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
