"""Two made-up tools, installed as Homebrew, uv, pipx and pip lay them out, and
stub installers that upgrade them."""

from __future__ import annotations

import json
import re
import shlex
import shutil
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import catkit_py
from catkit_py import selfupgrade
from catkit_py.selfupgrade import Install, Tool

LIB = f"python{sys.version_info[0]}.{sys.version_info[1]}"  # of the Python running the tests
OLD = "0.8.0"  # the version that is running
NEW = "99.1.0"  # the release that is out
ROUTES = ("homebrew", "uv", "pipx", "pip")

SAME = Tool("plume", "plume", "acme/tap/plume", "plume", OLD)
MIXED = Tool("qz", "quartz-cli", "acme-labs/tools/quartzite", "quartz_app", OLD)
TOOLS = (SAME, MIXED)


def keg_name(tool: Tool) -> str:
    return tool.formula.split("/")[2]


def sdist(tool: Tool, version: str) -> str:
    return f"{re.sub('[-_.]+', '_', tool.package).lower()}-{version}"


def formula(sdist: str) -> str:
    """A formula that builds from the file `sdist`.tar.gz."""
    files = "https://files.pythonhosted.org/packages/6e/66/8b"
    return f"""\
class Made < Formula
  homepage "https://example.org/made-up"
  url "{files}/{sdist}.tar.gz"
  sha256 "78"

  resource "textual" do
    url "{files}/textual-8.2.8.tar.gz"
  end
end
"""


@dataclass
class Layout:
    """An installed tool."""

    tool: Tool
    prefix: Path  # the environment

    @property
    def folder(self) -> Path:
        """Where the environment has its packages."""
        return self.prefix / "lib" / LIB / "site-packages"

    @property
    def package(self) -> Path:
        return self.folder / self.tool.module

    @property
    def python(self) -> Path:
        return self.prefix / "bin" / "python"

    @property
    def command(self) -> Path:
        return self.prefix / "bin" / self.tool.command

    def detect(self) -> Install:
        return self.running(self.folder)

    def running(self, folder: Path) -> Install:
        """As this environment's Python sees it when it runs the copy in `folder`."""
        return selfupgrade._detect_in(self.tool, self.prefix, folder, self.python, [self.folder])


def environment(
    tool: Tool,
    prefix: Path,
    installer: str | None,
    direct_url: object = None,
    version: str = OLD,
) -> Layout:
    at = Layout(tool, prefix)
    at.package.mkdir(parents=True)
    (at.prefix / "bin").mkdir()
    (at.package / "__init__.py").write_text("")
    info = at.folder / f"{sdist(tool, version)}.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(
        f"Metadata-Version: 2.4\nName: {tool.package}\nVersion: {version}\n"
    )
    if installer is not None:
        (info / "INSTALLER").write_text(installer)
    if direct_url is not None:
        text = direct_url if isinstance(direct_url, str) else json.dumps(direct_url)
        (info / "direct_url.json").write_text(text)
    return at


def homebrew(tool: Tool, top: Path, version: str = OLD) -> Layout:
    # Homebrew runs pip on the unpacked sdist, so pip notes a local path.
    built = {"url": f"file:///private/tmp/{sdist(tool, version)}", "dir_info": {}}
    keg = top / "Cellar" / keg_name(tool) / version
    return environment(tool, keg / "libexec", "pip", built, version)


def uv_tool(tool: Tool, top: Path, name: str | None = None, direct_url: object = None) -> Layout:
    at = environment(tool, top / "uv/tools" / (name or tool.package), "uv", direct_url)
    (at.prefix / "uv-receipt.toml").write_text(
        f'[tool]\nrequirements = [{{ name = "{name or tool.package}" }}]\n'
        f'entrypoints = [{{ name = "{tool.command}", '
        f"install-path = {json.dumps(str(top / 'bin' / tool.command))} }}]\n"
    )
    return at


def pipx(
    tool: Tool, top: Path, name: str | None = None, package: str | None = None, venvs: str = "venvs"
) -> Layout:
    package = package or tool.package
    at = environment(tool, top / "pipx" / venvs / (name or package), "uv")  # pipx can use uv
    (at.prefix / "pipx_metadata.json").write_text(
        json.dumps({"main_package": {"package": package, "package_or_url": package}})
    )
    return at


def laid_out(route: str, tool: Tool, top: Path) -> Layout:
    if route == "pip":
        return environment(tool, top / "venv", "pip\n")
    return {"homebrew": homebrew, "uv": uv_tool, "pipx": pipx}[route](tool, top)


def real(at: Layout, main: str = "") -> Layout:
    """Gives `at` a real Python, catkit-py, and `main` as what its module runs."""
    python = Path(sys.executable).resolve()
    for name in ("python", "python3"):
        (at.prefix / "bin" / name).unlink(missing_ok=True)
        (at.prefix / "bin" / name).symlink_to(python)
    (at.prefix / "pyvenv.cfg").write_text(f"home = {python.parent}\n")
    ignored = shutil.ignore_patterns("__pycache__")
    shutil.copytree(Path(catkit_py.__file__).parent, at.folder / "catkit_py", ignore=ignored)
    (at.package / "__main__.py").write_text(main)
    return at


def described(tool: Tool) -> str:
    """`tool` as the code of a program that uses catkit-py."""
    names: Sequence[str] = (tool.command, tool.package, tool.formula, tool.module, tool.version)
    return f"selfupgrade.Tool{tuple(names)!r}"


@dataclass
class Machine:
    """Stub installers on PATH, which change the version the installed copy says.
    Each logs its arguments and folder and prints a line."""

    top: Path

    @property
    def path(self) -> Path:
        return self.top / "path"

    @property
    def version(self) -> Path:
        """What the installed copy says its version is."""
        return self.top / "version"

    def quoted(self, name: str) -> str:
        return shlex.quote(str(self.top / name))

    def script(self, path: Path, body: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.unlink(missing_ok=True)
        path.write_text(f"#!/bin/sh\n{body}\n")
        path.chmod(0o755)

    def installer(self, path: Path, then: str = "", code: int = 0) -> None:
        self.script(
            path,
            f'echo "$(basename "$0") $*" >> {self.quoted("log")}\n'
            f"pwd -P >> {self.quoted('folders')}\n"
            f'echo "installer output"\necho "installer errors" >&2\n{then}\nexit {code}',
        )

    def says(self, tool: Tool) -> str:
        return f'echo "{tool.command} $(cat {self.quoted("version")})"'

    @property
    def sets_new(self) -> str:
        return f"echo {NEW} > {self.quoted('version')}"

    @property
    def runs(self) -> list[str]:
        """What the installers were run with."""
        log = self.top / "log"
        return log.read_text().splitlines() if log.exists() else []

    @property
    def folders(self) -> set[str]:
        """Where they ran."""
        return set((self.top / "folders").read_text().splitlines())

    def install(self, route: str, tool: Tool) -> Layout:
        """`tool` by `route`, with a stub installer that upgrades it."""
        at = laid_out(route, tool, self.top)
        self.version.write_text(OLD)
        if route == "pip":  # the environment's own Python upgrades, and says the version
            says = f'case "$*" in *--version) {self.says(tool)}; exit;; esac'
            self.installer(at.python, self.sets_new)
            text = at.python.read_text()
            at.python.write_text(text.replace("\n", f"\n{says}\n", 1))
            return at
        self.script(Path(at.detect().ask[0]), self.says(tool))
        if route == "homebrew":
            self.installer(self.path / "brew", f'[ "$1" = update ] || {self.sets_new}')
        else:
            self.installer(self.path / route, self.sets_new)
        return at

    def install_real(self, route: str, tool: Tool) -> Layout:
        """`tool` by `pip` or `pipx`, whose upgrade really runs `python -m pip`.
        pipx up to 1.8 does, and on Python 3.10 PYTHONSAFEPATH means nothing."""
        at = self.install(route, tool)
        says = f"print({tool.command!r}, open({str(self.version)!r}).read())\n"
        real(at, says)
        (at.folder / "pip.py").write_text(f"open({str(self.version)!r}, 'w').write({NEW!r})\n")
        if route == "pipx":
            python = f"$PIPX_HOME/venvs/{tool.package}/bin/python"
            runs_pip = f'unset PYTHONSAFEPATH\n"{python}" -m pip install || exit 1'
            self.installer(self.path / "pipx", runs_pip)
        return at


def plant(project: Path, *names: str) -> Path:
    """Folders in `project` that leave a trace when they are imported."""
    trace = project / "trace"
    for name in names:
        (project / name).mkdir(parents=True)
        for file in ("__init__.py", "__main__.py"):
            (project / name / file).write_text(f"open({str(trace)!r}, 'w')\n")
    return trace
