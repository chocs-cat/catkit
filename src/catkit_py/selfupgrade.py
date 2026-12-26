"""How a command-line tool upgrades itself (docs/design.md, *Upgrading and
release notices*): how the running copy was installed, the newest version that
install can get, upgrading it, and starting the new copy.

The install is read from the copy that is running, its environment and its
package's metadata, never from whichever command is on PATH.

An installer may delete or replace the files of the process that runs it:
Homebrew removes the old keg, Python and all. So everything is imported up here,
and nothing that `run` or a function called after it does may import more, the
standard library's own late imports included."""

from __future__ import annotations

import http.client
import importlib
import json
import os
import re
import shlex
import shutil
import signal
import site
import subprocess
import sys
import sysconfig
import termios
import threading
import tomllib
import urllib.error
import urllib.request
from collections.abc import Collection, Generator, Mapping, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path
from types import FrameType
from typing import IO, Any

__all__ = [
    "Install",
    "LookupFailed",
    "Tool",
    "UpgradeResult",
    "by_hand",
    "ctrl_c_noted",
    "detect",
    "forget_typing",
    "latest",
    "plan",
    "restart_command",
    "run",
]

LATEST_TIMEOUT_S = 5
VERSION_TIMEOUT_S = 60  # the first run after an upgrade compiles everything

# Every program started here runs in this folder, never in the user's: that can be
# a cloned project's, and `python -m` looks for its module in the current folder
# first. `-P` and PYTHONSAFEPATH come on top and aren't enough alone: Python before
# 3.11 knows neither, and an installer may run on one.
NEUTRAL = "/"  # always there, and no project's


@dataclass(frozen=True)
class Tool:
    """What a tool says about itself. The names can all differ."""

    command: str  # the command it installs
    package: str  # its name on PyPI
    formula: str  # its full Homebrew name, owner/tap/name
    module: str  # its import package, which runs with `python -m`
    version: str  # the version that is running


# --- how it was installed ---------------------------------------------------------


@dataclass(frozen=True)
class Install:
    """How the running copy of a tool was installed."""

    via: str | None  # homebrew | uv | pipx | pip; None when it can't be upgraded
    reason: str = ""  # then: why, and what to do instead
    commands: tuple[tuple[str, ...], ...] = ()  # what upgrades it, in order
    ask: tuple[str, ...] = ()  # prints the installed version, also after an upgrade
    env: Mapping[str, str] = field(default_factory=dict)  # for the commands
    place: str = ""  # tells it from other installs; an upgrade doesn't change it


def detect(tool: Tool) -> Install:
    """How the copy of `tool` that is running was installed."""
    # The folder and not a file in it, which can be a link into uv's cache.
    package = Path(next(iter(importlib.import_module(tool.module).__path__)))
    # Not site.getsitepackages(): in an environment that sees the system's
    # packages, that lists the system's folder too.
    sites = {Path(sysconfig.get_path(scheme)) for scheme in ("purelib", "platlib")}
    user = Path(site.getusersitepackages()) if site.ENABLE_USER_SITE else None
    folder = package.resolve().parents[tool.module.count(".")]
    return _detect_in(tool, Path(sys.prefix), folder, Path(sys.executable), sites, user)


def _detect_in(
    tool: Tool,
    prefix: Path,
    folder: Path,
    python: Path,
    sites: Collection[Path],
    user_site: Path | None = None,
) -> Install:
    """How the copy whose package is in `folder` was installed, in the environment
    `prefix` that `python` runs. `sites` are the folders that environment installs
    packages in, which can be outside `prefix` (Homebrew's Python), and `user_site`
    the user's own, when `python` looks there.

    `python` can also run a copy from outside its environment. Upgrading the
    environment would then leave that copy as it is (DEC-1)."""
    folder = folder.resolve()
    here = folder in {s.resolve() for s in sites}
    # Homebrew first: it builds from a local path, as a source install does.
    keg = tool.formula.rsplit("/", 1)[-1]
    in_keg = re.match(rf"(.+)/Cellar/{re.escape(keg)}/[^/]+(/|$)", prefix.resolve().as_posix())
    if here and in_keg:
        # Not the keg, which is one version's: this link moves to the new one.
        opt = f"{in_keg[1]}/opt/{keg}"
        brew = _brew(Path(in_keg[1]))
        return Install(
            "homebrew",
            commands=((brew, "update"), (brew, "upgrade", tool.formula)),
            ask=(f"{opt}/bin/{tool.command}", "--version"),
            place=opt,
        )
    dist, elsewhere = _distribution(tool, folder)
    if dist is None:
        where = _tilde(folder)
        return _cannot(f"it runs from source files in {where}, not from an installed package")
    if why := _direct(dist):
        return _cannot(why)
    if elsewhere:
        return _cannot(f"it runs from files in {_tilde(folder)}, not from the installed package")

    # The tools' own files before INSTALLER, which says uv for a pipx that uses uv.
    if here and (prefix / "uv-receipt.toml").is_file():
        return _uv_tool(tool, prefix)
    if here and (prefix / "pipx_metadata.json").is_file():
        return _pipx(tool, prefix)
    installer = (dist.read_text("INSTALLER") or "").strip()
    user = not here and user_site is not None and folder == user_site.resolve()
    if installer in ("pip", "uv") and not (here or user):
        return _cannot(
            f"its files are in {_tilde(folder)}, outside the environment that runs it, "
            f"{_tilde(prefix)}: upgrade it where it was installed"
        )
    if installer == "pip":
        # --no-user: where pip may not write to the environment, it would
        # otherwise put a second copy in the user's own folder.
        where = "--user" if user else "--no-user"
        return Install(
            "pip",
            # -P: not a folder of that name in the current directory.
            commands=(
                (str(python), "-P", "-m", "pip", "install", "--upgrade", where, tool.package),
            ),
            ask=(str(python), "-P", "-m", tool.module, "--version"),
            # Not `python`: one environment's has several names, and one folder
            # can hold several versions' interpreters.
            place=str(folder),
        )
    if installer == "uv":
        in_place = ("uv", "pip", "install", "--python", str(prefix), "--upgrade", tool.package)
        return _cannot(
            f"uv put it in {_tilde(prefix)}, but not as a uv tool: use "
            f"`uvx --from {tool.package}@latest {tool.command}` for a one-off run, or upgrade "
            f"that environment with `{_from_neutral(shlex.join(in_place))}`"
        )
    by = f"{installer} installed it" if installer else "nothing says what installed it"
    return _cannot(f"{by}: upgrade it with what you installed it with")


def _cannot(reason: str) -> Install:
    return Install(None, reason=reason)


def _tilde(path: Path) -> str:
    """`path` for people, with the home folder as ~."""
    try:
        return f"~/{path.relative_to(Path.home())}"
    except (ValueError, RuntimeError):  # not in it, or there is none
        return str(path)


def _normalized(package: str) -> str:
    """A package's name as installers write it: PyPI takes several spellings."""
    return re.sub(r"[-_.]+", "-", package).lower()


def _brew(prefix: Path) -> str:
    """The Homebrew that has the install: by name, unless PATH has another one's."""
    own, found = prefix / "bin" / "brew", shutil.which("brew")
    if own.is_file() and not (found and Path(found).samefile(own)):
        return str(own)
    return "brew"


def _distribution(tool: Tool, folder: Path) -> tuple[metadata.Distribution | None, bool]:
    """The metadata of the installed package, and whether it is elsewhere than
    beside its files, as an editable install's is."""
    for beside in metadata.distributions(name=tool.package, path=[str(folder)]):
        return beside, False
    for found in metadata.distributions(name=tool.package):
        return found, True
    return None, False


def _direct(dist: metadata.Distribution) -> str:
    """Why an install that didn't come from PyPI can't be upgraded; "" for one
    that did. pip and uv note where the others came from (PEP 610)."""
    text = dist.read_text("direct_url.json")
    if text is None:
        return ""
    try:
        data = json.loads(text)
        url = str(data["url"])
        editable = bool(data.get("dir_info", {}).get("editable"))
        git = "vcs_info" in data
    except (ValueError, KeyError, TypeError, AttributeError):
        return "it wasn't installed from PyPI, and its direct_url.json can't be read"
    where = _tilde(Path(urllib.request.url2pathname(url.removeprefix("file://"))))
    if editable:
        return f"it is an editable install of {where}: update that checkout instead"
    if git:
        return f"it was installed from git ({url}): install it from there again"
    if url.startswith("file://"):
        return f"it was installed from {where}, not from PyPI: install it from there again"
    return f"it was installed from {url}, not from PyPI: install it from there again"


def _uv_tool(tool: Tool, prefix: Path) -> Install:
    if _normalized(prefix.name) != _normalized(tool.package):
        return _cannot(f"it was added to another uv tool, {prefix.name}: upgrade that one")
    # This tool, wherever uv would look now; and its command stays where it is,
    # which uv would otherwise move to today's directory for commands.
    env = {"UV_TOOL_DIR": str(prefix.parent)}
    try:
        receipt = tomllib.loads((prefix / "uv-receipt.toml").read_text(encoding="utf-8"))
        commands = {e["name"]: e["install-path"] for e in receipt["tool"]["entrypoints"]}
        env["UV_TOOL_BIN_DIR"] = str(Path(commands[tool.command]).parent)
    except (OSError, ValueError, LookupError, TypeError):
        pass  # another uv's receipt: uv decides
    return Install(
        "uv",
        commands=(("uv", "tool", "upgrade", tool.package),),
        ask=(str(prefix / "bin" / tool.command), "--version"),
        env=env,
        place=str(prefix),
    )


def _pipx(tool: Tool, prefix: Path) -> Install:
    try:
        data = json.loads((prefix / "pipx_metadata.json").read_text(encoding="utf-8"))
        package = str(data["main_package"]["package"])
    except (OSError, ValueError, LookupError, TypeError):
        return _cannot(f"pipx's record of it, in {_tilde(prefix)}, can't be read")
    if _normalized(package) != _normalized(tool.package):
        return _cannot(f"it was injected into {package}'s pipx environment: upgrade it there")
    if prefix.parent.name != "venvs":
        keep = _from_neutral(shlex.join(("pipx", "install", tool.package)))
        return _cannot(f"it is a one-off `pipx run`: use `{keep}` to keep it")
    home = prefix.parent.parent
    shared = home == Path(os.environ.get("PIPX_GLOBAL_HOME") or "/opt/pipx")
    return Install(
        "pipx",
        # The folder's name, not the package's: `pipx install --suffix` adds to it.
        commands=(("pipx", "upgrade", *(["--global"] if shared else []), prefix.name),),
        ask=(str(prefix / "bin" / tool.command), "--version"),
        # pipx up to 1.8 at least runs `python -m pip`, which PYTHONSAFEPATH keeps
        # from importing the current folder's files on Python 3.11 and later. pipx
        # may run on an older one: only NEUTRAL covers that.
        env={"PYTHONSAFEPATH": "1", "PIPX_GLOBAL_HOME" if shared else "PIPX_HOME": str(home)},
        place=str(prefix),
    )


# --- the newest version -----------------------------------------------------------


class LookupFailed(Exception):
    """The newest version can't be found out; the message says why, for people."""


def latest(tool: Tool, install: Install) -> str:
    """The newest version that upgrading `install` would get. LookupFailed when
    that can't be found out, which is not the same as having it."""
    if install.via is None:
        raise LookupFailed(f"this install can't be upgraded: {install.reason}")
    if install.via == "homebrew":
        owner, tap, name = tool.formula.split("/")
        repository = f"https://raw.githubusercontent.com/{owner}/homebrew-{tap}"
        return _from_formula(tool, _fetch(tool, f"{repository}/HEAD/Formula/{name}.rb"))
    answer = _fetch(tool, f"https://pypi.org/pypi/{tool.package}/json")
    return _from_pypi(tool, answer, sys.version_info[:3])


def _fetch(tool: Tool, url: str) -> str:
    agent = {"User-Agent": f"{tool.command}/{tool.version}"}
    host = url.split("/")[2]
    try:
        request = urllib.request.Request(url, headers=agent)
        with urllib.request.urlopen(request, timeout=LATEST_TIMEOUT_S) as response:
            return response.read().decode()
    except urllib.error.HTTPError as e:
        raise LookupFailed(f"{host} answered {e.code}") from e
    except (OSError, http.client.HTTPException) as e:
        raise LookupFailed(f"couldn't reach {host}") from e
    except ValueError as e:
        raise LookupFailed(f"{host} gave an answer {tool.command} can't read") from e


def _from_formula(tool: Tool, text: str) -> str:
    """The formula has no version line: its sdist's name has it."""
    sdist = "[-_.]".join(re.escape(part) for part in re.split(r"[-_.]+", tool.package))
    m = re.search(rf'^\s*url "[^"]*/(?i:{sdist})-(\d[^/"]*)\.tar\.gz"', text, re.MULTILINE)
    if not m or not _is_final(m[1]):
        raise LookupFailed(f"the formula {tool.formula} names no version {tool.command} can read")
    return m[1]


def _from_pypi(tool: Tool, text: str, python: tuple[int, ...]) -> str:
    """The newest release pip, pipx and uv would install on `python`."""
    try:
        releases = json.loads(text)["releases"]
        usable = [
            version
            for version, files in releases.items()
            if _is_final(version)
            and any(
                not f.get("yanked") and _python_ok(f.get("requires_python"), python) for f in files
            )
        ]
    except (ValueError, LookupError, TypeError, AttributeError) as e:
        raise LookupFailed(f"PyPI gave an answer {tool.command} can't read") from e
    if not usable:
        raise LookupFailed("PyPI lists no release for this Python")
    return max(usable, key=_order)


def _is_final(version: str) -> bool:
    """Whether it is the version of a release, and not of a pre-release."""
    return re.fullmatch(r"\d+(\.\d+)*(\.post\d+)?", version) is not None


_VERSION = re.compile(r"(\d+(?:\.\d+)*)(?:\.post(\d+))?(.*)")


def _order(version: str) -> tuple[tuple[int, ...], int]:
    """Sorts versions: a pre-release before its release, a post-release after."""
    m = _VERSION.match(version)
    if not m:
        return (), 0
    release = tuple(int(n) for n in m[1].split("."))
    while release and release[-1] == 0:  # 1.0 and 1.0.0 are one version
        release = release[:-1]
    if m[3] and not m[3].startswith("+"):
        return release, -2
    return release, int(m[2]) if m[2] else -1


def _is_newer(candidate: str, installed: str) -> bool:
    return _order(candidate) > _order(installed)


def _python_ok(requires: object, python: tuple[int, ...]) -> bool:
    """Whether `python` meets a Requires-Python. One that can't be read isn't met:
    offering a version the upgrade then can't get would be worse."""
    if requires is None or requires == "":
        return True
    if not isinstance(requires, str):
        return False
    clauses = [c.strip() for c in requires.split(",")]
    return all(_clause_ok(c, python) for c in clauses if c)


def _clause_ok(clause: str, python: tuple[int, ...]) -> bool:
    m = re.fullmatch(r"(~=|==|!=|<=|>=|<|>)\s*(\d+(?:\.\d+)*)(\.\*)?", clause)
    if not m or (m[3] and m[1] not in ("==", "!=")):
        return False
    op, wanted = m[1], tuple(int(n) for n in m[2].split("."))
    if op == "~=" and len(wanted) < 2:
        return False
    size = max(len(wanted), len(python))

    def pad(v: tuple[int, ...]) -> tuple[int, ...]:
        return v + (0,) * (size - len(v))

    have, want = pad(python), pad(wanted)
    same = have[: len(wanted)] == wanted if m[3] else have == want
    return {
        "~=": have >= want and have[: len(wanted) - 1] == wanted[:-1],
        "==": same,
        "!=": not same,
        "<=": have <= want,
        ">=": have >= want,
        "<": have < want,
        ">": have > want,
    }[op]


# --- upgrading --------------------------------------------------------------------


@dataclass
class UpgradeResult:
    """What `plan` or `run` came to. Tools print these fields as JSON."""

    action: str  # upgraded | current | planned | failed | unsupported
    commands: list[list[str]] = field(default_factory=list)  # run, or to run
    before: str | None = None  # the version installed before
    after: str | None = None  # the one installed now
    latest: str | None = None  # the newest one this install can get, when known
    via: str | None = None  # homebrew | uv | pipx | pip
    error: str = ""


def plan(tool: Tool, install: Install) -> UpgradeResult:
    """What upgrading `install` would do; runs no installer. "planned" when there
    is a newer version to get.

    The install may have been upgraded since this copy started. So once there is
    something newer than the running copy, the installed one is asked its
    version, and what it says counts (DEC-2)."""
    before = tool.version
    if install.via is None:
        why = f"{tool.command} can't upgrade this install: {install.reason}"
        return UpgradeResult("unsupported", before=before, after=before, error=why)
    commands = [list(argv) for argv in install.commands]
    result = UpgradeResult("failed", commands, before, before, via=install.via)
    try:
        result.latest = latest(tool, install)
    except LookupFailed as e:
        result.error = (
            f"couldn't find out {tool.command}'s newest version: {e}. "
            f"To upgrade anyway: {by_hand(install)}"
        )
        return result
    if _is_newer(result.latest, before):
        result.before = result.after = _installed_version(install.ask) or before
    if not _is_newer(result.latest, result.before or ""):
        result.action, result.commands = "current", []
        return result
    if not shutil.which(commands[0][0]):
        result.error = (
            f"{commands[0][0]} isn't on PATH, and {tool.command} was installed with it. "
            f"To upgrade by hand: {by_hand(install)}"
        )
        return result
    result.action, result.after = "planned", None
    return result


def run(
    tool: Tool, install: Install, planned: UpgradeResult, *, output: IO[Any] | int | None = None
) -> UpgradeResult:
    """Do what `plan` planned for `install`; anything but a "planned" result comes
    back as it is. The commands have the terminal's input, so sudo and
    confirmation prompts work. Both their output streams go to `output`, a file or
    a descriptor, when it is given (DEC-5).

    It is "upgraded" only when the installed copy then says a newer version: an
    installer can succeed having done nothing, as uv does for a pinned install.

    Ctrl-C is the installer's to act on (DEC-4): this waits for it to end, starts
    no further command, and still asks which version is installed now."""
    if planned.action != "planned":
        return planned
    result = UpgradeResult("failed", planned.commands, planned.before, None, planned.latest)
    result.via = install.via
    env = {**os.environ, "PWD": NEUTRAL, **install.env}
    with ctrl_c_noted() as pressed:
        for argv in planned.commands:
            if pressed:
                result.error = f"interrupted before {shlex.join(argv)}"
                break
            try:
                status = subprocess.run(
                    argv, stdout=output, stderr=output, env=env, cwd=NEUTRAL, check=False
                ).returncode
            except OSError as e:
                result.error = f"couldn't run {shlex.join(argv)}: {e.strerror or e}"
                break
            if status != 0:
                how = "was interrupted" if pressed else f"exited with status {status}"
                result.error = f"{shlex.join(argv)} {how}"
                break
        interrupted = bool(result.error and pressed)
        result.after = _installed_version(install.ask)
    name = tool.command
    if interrupted:
        now = f"{name} {result.after} is" if result.after else f"no {name} that says its version is"
        result.error += f"; {now} installed now"
    if result.error:
        return result
    finished = f"{shlex.join(planned.commands[-1])} finished, but"
    if result.after is None:
        result.error = f"{finished} the installed {name} doesn't say its version"
    elif not _is_newer(result.after, result.before or ""):
        result.error = (
            f"{finished} {name} is still {result.after}, not {result.latest}: "
            "the install may be pinned to a version"
        )
    else:
        result.action = "upgraded"
    return result


class _Noted:
    """A handler for Ctrl-C that only notes it."""

    def __init__(self) -> None:
        self.pressed: list[int] = []

    def __call__(self, number: int, frame: FrameType | None) -> None:
        self.pressed.append(number)


@contextmanager
def ctrl_c_noted() -> Generator[list[int]]:
    """Ctrl-C reaches every program in the terminal's foreground, the tool too.
    Within this it only adds to the list, so that the tool outlives the installer.
    A program started meanwhile still gets Ctrl-C as usual: exec resets a handler.

    One within another shares its list: what was pressed before `run` keeps it
    from starting anything, and what is pressed during it is known after. Where the
    tool was told to ignore Ctrl-C, or outside the main thread, which gets no
    signals, nothing changes."""
    before = signal.getsignal(signal.SIGINT)
    if isinstance(before, _Noted):
        yield before.pressed
        return
    noted = _Noted()
    if before is signal.SIG_IGN or threading.current_thread() is not threading.main_thread():
        yield noted.pressed
        return
    signal.signal(signal.SIGINT, noted)
    try:
        yield noted.pressed
    finally:
        signal.signal(signal.SIGINT, before or signal.SIG_DFL)


def by_hand(install: Install, *commands: Sequence[str]) -> str:
    """`commands`, or all of `install`'s, as one line for the user's shell that does
    what `run` does: in NEUTRAL, and with `install.env`, without which it could
    upgrade another install."""
    env = [f"{k}={shlex.quote(v)}" for k, v in install.env.items()]
    lines = [" ".join([*env, shlex.join(argv)]) for argv in commands or install.commands]
    return _from_neutral(" && ".join(lines)) if lines else ""


def _from_neutral(line: str) -> str:
    """`line` for the user's shell, run in NEUTRAL while that shell stays where it
    is: in a subshell, or for fish, which has none, in a shell of its own (DEC-3)."""
    line = f"cd {NEUTRAL} && {line}"
    if Path(os.environ.get("SHELL", "")).name != "fish":
        return f"({line})"
    # Quoted for fish, where a backslash escapes in single quotes too.
    quoted = line.replace("\\", "\\\\").replace("'", "\\'")
    return f"sh -c '{quoted}'"


_SAID = re.compile(r"\d+\.\d+\S*")


def _installed_version(ask: Sequence[str]) -> str | None:
    """The version of the copy that is installed now, or None when it can't say.
    It is asked out of Ctrl-C's reach: pressing it again mustn't lose the answer."""
    try:
        out = subprocess.run(
            ask,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=VERSION_TIMEOUT_S,
            cwd=NEUTRAL,
            env={**os.environ, "PWD": NEUTRAL},
            start_new_session=True,
            check=True,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    # Not text=True, which can import the locale's codec.
    m = _SAID.search(out.decode("utf-8", "replace"))
    return m[0] if m else None


# --- restarting -------------------------------------------------------------------


def restart_command(install: Install, started: Sequence[str], after: str | None) -> list[str]:
    """What starts the installed copy, now at version `after`, once it has replaced
    this one, which `started` runs. By that same command when it leads to the
    installed copy, so that the tool keeps the name it was started by. The path can
    be gone, or still be an old copy's, such as a keg Homebrew hasn't cleaned up."""
    same = list(started)
    if len(same) > 2 and same[-2] == "-m" and "-P" not in same:
        same.insert(1, "-P")  # not a folder of that name in the current directory
    if same and "/" in same[0]:
        with suppress(OSError):  # the current directory is gone
            same[0] = str(Path(same[0]).absolute())  # it is asked from NEUTRAL
    if after is not None and _installed_version([*same, "--version"]) == after:
        return same
    return list(install.ask[:-1])


def forget_typing() -> None:
    """Drop what was typed while an installer ran: meant for it, or for nothing,
    it would act in the tool that comes back."""
    with suppress(OSError, ValueError, AttributeError, termios.error):
        termios.tcflush(sys.stdin.fileno(), termios.TCIFLUSH)
