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

import importlib
import json
import os
import re
import shlex
import shutil
import site
import sys
import sysconfig
import tomllib
import urllib.request
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path

__all__ = ["Install", "Tool", "detect"]

NEUTRAL = "/"  # always there, and no project's folder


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


# --- upgrading --------------------------------------------------------------------


def _from_neutral(line: str) -> str:
    """`line` for the user's shell, run in NEUTRAL while that shell stays where it
    is: in a subshell, or for fish, which has none, in a shell of its own (DEC-3)."""
    line = f"cd {NEUTRAL} && {line}"
    if Path(os.environ.get("SHELL", "")).name != "fish":
        return f"({line})"
    # Quoted for fish, where a backslash escapes in single quotes too.
    quoted = line.replace("\\", "\\\\").replace("'", "\\'")
    return f"sh -c '{quoted}'"
