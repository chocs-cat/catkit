"""How the running copy of a tool was installed (design.md, *Finding the install*)."""

from __future__ import annotations

import dataclasses
import json
import os
import pwd
import subprocess
import urllib.request
from pathlib import Path

import pytest

import catkit_py
from catkit_py import selfupgrade
from catkit_py.selfupgrade import Tool, detect
from tests import installs
from tests.installs import MIXED, NEW, ROUTES, SAME, TOOLS

both = pytest.mark.parametrize("tool", TOOLS, ids=["same", "mixed"])


def executable(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("")
    path.chmod(0o755)


@pytest.mark.parametrize(
    ("tool", "formula", "command"),
    [
        (SAME, "acme/tap/plume", "opt/plume/bin/plume"),
        (MIXED, "acme-labs/tools/quartzite", "opt/quartzite/bin/qz"),
    ],
)
def test_homebrew(
    top: Path, monkeypatch: pytest.MonkeyPatch, tool: Tool, formula: str, command: str
) -> None:
    at = installs.homebrew(tool, top)
    install = at.detect()
    assert (install.via, install.reason, install.env) == ("homebrew", "", {})
    assert install.commands == (("brew", "update"), ("brew", "upgrade", formula))
    assert install.ask == (str(top / command), "--version")
    # Another Homebrew on PATH doesn't have this install.
    executable(top / "bin/brew")
    executable(top / "other/bin/brew")
    monkeypatch.setenv("PATH", str(top / "other/bin"))
    assert [c[0] for c in at.detect().commands] == [str(top / "bin/brew")] * 2
    monkeypatch.setenv("PATH", str(top / "bin"))
    assert [c[0] for c in at.detect().commands] == ["brew"] * 2


@pytest.mark.parametrize(("tool", "package"), [(SAME, "plume"), (MIXED, "quartz-cli")])
def test_uv_tool(top: Path, tool: Tool, package: str) -> None:
    at = installs.uv_tool(tool, top)
    install = at.detect()
    assert (install.via, install.reason) == ("uv", "")
    assert install.commands == (("uv", "tool", "upgrade", package),)
    assert install.ask == (str(at.command), "--version")
    assert install.env == {"UV_TOOL_DIR": str(top / "uv/tools"), "UV_TOOL_BIN_DIR": f"{top}/bin"}
    (at.prefix / "uv-receipt.toml").write_text("[tool]\n")  # another uv's
    assert at.detect().env == {"UV_TOOL_DIR": str(top / "uv/tools")}


@pytest.mark.parametrize(("tool", "package"), [(SAME, "plume"), (MIXED, "quartz-cli")])
def test_pipx(top: Path, monkeypatch: pytest.MonkeyPatch, tool: Tool, package: str) -> None:
    at = installs.pipx(tool, top)
    install = at.detect()
    assert (install.via, install.commands) == ("pipx", (("pipx", "upgrade", package),))
    assert install.ask == (str(at.command), "--version")
    assert install.env == {"PYTHONSAFEPATH": "1", "PIPX_HOME": str(top / "pipx")}
    # `pipx install --suffix @old` names the environment, and the upgrade takes that name.
    named = installs.pipx(tool, top, f"{package}@old", package)
    assert named.detect().commands == (("pipx", "upgrade", f"{package}@old"),)
    monkeypatch.setenv("PIPX_GLOBAL_HOME", str(top / "pipx"))
    install = at.detect()
    assert install.commands == (("pipx", "upgrade", "--global", package),)
    assert install.env == {"PYTHONSAFEPATH": "1", "PIPX_GLOBAL_HOME": str(top / "pipx")}


@pytest.mark.parametrize(
    ("tool", "package", "module"), [(SAME, "plume", "plume"), (MIXED, "quartz-cli", "quartz_app")]
)
def test_pip(top: Path, tool: Tool, package: str, module: str) -> None:
    at = installs.laid_out("pip", tool, top)
    python, pip = str(at.python), ("-P", "-m", "pip", "install", "--upgrade")
    install = at.detect()
    assert (install.via, install.reason, install.env) == ("pip", "", {})
    assert install.commands == ((python, *pip, "--no-user", package),)
    assert install.ask == (python, "-P", "-m", module, "--version")
    # The user's own folder, and a Python whose folder for packages is outside
    # its prefix, as Homebrew's is.
    other = top / "other"
    user = selfupgrade._detect_in(tool, other, at.folder, at.python, [other], at.folder)
    assert (user.via, user.commands) == ("pip", ((python, *pip, "--user", package),))
    outside = selfupgrade._detect_in(tool, other, at.folder, at.python, [at.folder])
    assert outside == install


def test_a_package_name_has_several_spellings(top: Path) -> None:
    tool = dataclasses.replace(MIXED, package="Quartz.CLI")
    assert installs.uv_tool(tool, top, "quartz-cli").detect().via == "uv"
    assert installs.pipx(tool, top, "quartz-cli", "quartz-cli").detect().via == "pipx"


@both
@pytest.mark.parametrize("route", ROUTES)
def test_an_upgrade_leaves_the_place(top: Path, route: str, tool: Tool) -> None:
    before = installs.laid_out(route, tool, top)
    places = {before.detect().place}
    if route == "homebrew":
        places.add(installs.homebrew(tool, top, NEW).detect().place)
    else:
        info = next(before.folder.glob("*.dist-info"))
        info.rename(info.with_name(f"{installs.sdist(tool, NEW)}.dist-info"))
        places.add(before.detect().place)
    assert len(places) == 1
    assert places != {""}


@both
@pytest.mark.parametrize("installer", ["pip", "uv"])
@pytest.mark.parametrize("route", ROUTES)
def test_a_copy_from_outside_the_environment_that_runs_it(
    top: Path, route: str, installer: str, tool: Tool
) -> None:
    """PYTHONPATH, or a virtual environment that sees the system's packages (DEC-1)."""
    outside = installs.environment(tool, top / "outside", installer).folder
    install = installs.laid_out(route, tool, top).running(outside)
    assert (install.via, install.commands, install.ask) == (None, (), ())
    assert str(outside) in install.reason


@both
@pytest.mark.parametrize(
    ("installer", "direct_url", "reason"),
    [
        ("uv", {"url": "file:///src/it", "dir_info": {"editable": True}}, "editable"),
        ("pip", {"url": "file:///src/it", "dir_info": {}}, "/src/it"),
        ("pip", {"url": "file:///dl/it.whl", "archive_info": {}}, "/dl/it.whl"),
        ("pip", {"url": "https://example.org/t.whl", "archive_info": {}}, "https://example.org"),
        ("uv", {"url": "https://example.org/t", "vcs_info": {"vcs": "git"}}, "from git"),
        ("pip", "not json", "can't be read"),
        ("pip", "[]", "can't be read"),
        ("uv", None, "`uvx --from {tool.package}@latest {tool.command}`"),
        ("uv", None, "`(cd / && uv pip install --python "),
        ("debian", None, "debian"),
        (None, None, "nothing says"),
    ],
)
def test_it_cant_be_upgraded(
    top: Path, tool: Tool, installer: str | None, direct_url: object, reason: str
) -> None:
    install = installs.environment(tool, top / "env", installer, direct_url).detect()
    assert (install.via, install.commands, install.ask, install.place) == (None, (), (), "")
    assert reason.format(tool=tool) in install.reason


@both
def test_in_anothers_environment_or_for_one_run(top: Path, tool: Tool) -> None:
    added = installs.uv_tool(tool, top, "other-tool").detect()
    assert (added.via, "other-tool" in added.reason) == (None, True)
    injected = installs.pipx(tool, top, "ipython", "ipython").detect()
    assert (injected.via, "ipython" in injected.reason) == (None, True)
    once = installs.pipx(tool, top, "0a1b2c", tool.package, venvs="cache").detect()
    assert once.via is None
    assert f"(cd / && pipx install {tool.package})" in once.reason
    from_a_path = {"url": "file:///src/it", "dir_info": {}}
    assert installs.uv_tool(tool, top / "2", direct_url=from_a_path).detect().via is None
    unreadable = installs.pipx(tool, top / "2")
    (unreadable.prefix / "pipx_metadata.json").write_text("{")
    assert "can't be read" in unreadable.detect().reason


def test_source_files(top: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """With no metadata at all, and with that of an installed copy elsewhere."""
    at = installs.laid_out("pip", MIXED, top)
    source = top / "src"
    source.mkdir()
    assert "source files" in at.running(source).reason
    monkeypatch.syspath_prepend(at.folder)
    install = at.running(source)
    assert install.via is None
    assert f"files in {source}" in install.reason


def test_the_tests_own_catkit_is_editable() -> None:
    tool = Tool("catkit", "catkit-py", "acme/tap/catkit", "catkit_py", "0")
    install = detect(tool)
    assert install.via is None
    assert "editable" in install.reason
    assert str(Path(catkit_py.__file__).parents[2]) in install.reason


def seen(at: installs.Layout, python: str = "python", **env: str) -> dict[str, object]:
    """What a real Python that runs the copy in `at` detects."""
    code = (
        "import dataclasses, json; from catkit_py import selfupgrade; "
        f"i = selfupgrade.detect({installs.described(at.tool)}); "
        "print(json.dumps(dataclasses.asdict(i)))"
    )
    done = subprocess.run(
        [at.prefix / "bin" / python, "-P", "-c", code],
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ, **env},
    )
    return json.loads(done.stdout)


@both
@pytest.mark.parametrize("route", ROUTES)
def test_a_real_python(top: Path, route: str, tool: Tool) -> None:
    at = installs.real(installs.laid_out(route, tool, top))
    found = seen(at)
    expected = at.detect()
    assert (found["via"], found["place"]) == (route, expected.place)
    assert found["ask"] == list(expected.ask)
    assert seen(at, "python3")["place"] == expected.place


def test_a_real_python_running_another_environments_copy(top: Path) -> None:
    at = installs.real(installs.environment(MIXED, top / "a", "pip"))
    outside = installs.real(installs.environment(MIXED, top / "b", "pip")).folder
    found = seen(at, PYTHONPATH=str(outside))
    assert found["via"] is None
    assert str(outside) in str(found["reason"])


def test_the_suite_keeps_out_of_the_network_and_the_home_folder() -> None:
    assert Path.home() != Path(pwd.getpwuid(os.getuid()).pw_dir)
    with pytest.raises(pytest.fail.Exception, match="network"):
        urllib.request.urlopen("https://pypi.org")
