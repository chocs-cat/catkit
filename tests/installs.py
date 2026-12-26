"""Two made-up tools, installed as Homebrew, uv, pipx and pip lay them out, and
stub installers that upgrade them."""

from __future__ import annotations

import json
import re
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
        f'install-path = "{top}/bin/{tool.command}" }}]\n'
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
