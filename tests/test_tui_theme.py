"""The theme an app starts in, and what it is told when the user picks another."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any, ClassVar

import pytest
from textual.app import App, ComposeResult
from textual.binding import BindingType
from textual.command import Command, CommandInput, CommandList, CommandPalette
from textual.pilot import Pilot
from textual.widgets import Static

from catkit_py.tui import status
from tests.test_tui import Plume, drawn, drive, switch, wait_for


class Told(Plume):
    """It notes each word it is told, and the theme it has by then."""

    BINDINGS: ClassVar[list[BindingType]] = [("d", "toggle_dark", "Dark")]

    def __init__(self, **how: Any) -> None:
        super().__init__(**how)
        self.told: list[tuple[str, str]] = []

    def compose(self) -> ComposeResult:
        yield Static(status("ok", "synced"), id="status")

    def look_theme_picked(self, theme: str) -> None:
        self.told.append((theme, self.theme))


DARK, LIGHT = ("dark", "plume-dark"), ("light", "plume-light")


def look(app: App[Any]) -> tuple[object, ...]:
    """What tells a light app from a dark one."""
    colours = drawn(app.query_one("#status"), "synced")
    return app.theme, set(app.classes), colours, app.screen.styles.background


async def choose(pilot: Pilot[Any], typed: str, wanted: str) -> None:
    """Types in the palette that is open, and picks the command by its name."""
    palette = pilot.app.screen
    assert isinstance(palette, CommandPalette)
    commands = palette.query_one(CommandList)

    def names() -> list[str]:
        options = [commands.get_option_at_index(at) for at in range(commands.option_count)]
        return [str(option.hit.text) for option in options if isinstance(option, Command)]

    await pilot.press(*typed)
    await wait_for(pilot, lambda: wanted in names())
    commands.highlighted = names().index(wanted)
    await pilot.press("enter")
    await wait_for(pilot, lambda: pilot.app.screen is not palette)


async def pick(pilot: Pilot[Any], theme: str) -> None:
    """Picks the theme as a user does, from the palette's own key on."""
    await pilot.press("ctrl+p")
    await choose(pilot, "theme", "Theme")
    await wait_for(pilot, lambda: isinstance(pilot.app.screen, CommandPalette))
    assert pilot.app.screen.query_one(CommandInput).placeholder == "Search for themes…"
    await choose(pilot, theme, f"plume-{theme}")
    await pilot.pause()


def test_an_app_that_starts_light_is_as_one_switched_to_light():
    looks = []

    async def started(pilot: Pilot[Any]) -> None:
        looks.append(look(pilot.app))

    async def switched(pilot: Pilot[Any]) -> None:
        await switch(pilot, "plume-light")
        looks.append(look(pilot.app))

    app = Told(look_theme="light")
    assert app.has_class("-light-mode")
    assert not app.has_class("-dark-mode")
    drive(app, started)
    drive(Told(), switched)
    assert looks[0] == looks[1]
    assert looks[0][0] == "plume-light"


@pytest.mark.parametrize(
    "saved", [None, "dark", "", "Light", " light", "plume-light", "nord", 1, ["light"]]
)
def test_anything_but_light_starts_dark(saved: Any):
    looks = []

    async def steps(pilot: Pilot[Any]) -> None:
        looks.append(look(pilot.app))

    drive(Told(look_theme=saved), steps)
    drive(Told(), steps)
    assert looks[0] == looks[1]
    assert looks[0][0] == "plume-dark"


def test_the_environment_doesnt_change_a_light_start():
    code = "from tests.test_tui import Plume; print(Plume(look_theme='light').theme)"
    env = {**os.environ, "TEXTUAL_THEME": "nord"}
    top = Path(__file__).parents[1]
    ran = subprocess.run(
        [sys.executable, "-c", code], cwd=top, env=env, capture_output=True, text=True, check=True
    )
    assert ran.stdout.split() == ["plume-light"]


def test_a_pick_in_the_palette_is_told_once_the_theme_that_is_on_included():
    app = Told()

    async def steps(pilot: Pilot[Any]) -> None:
        await pick(pilot, "light")
        assert app.told == [LIGHT]
        await pick(pilot, "light")
        assert app.told == [LIGHT, LIGHT]
        await pick(pilot, "dark")
        assert app.told == [LIGHT, LIGHT, DARK]

    drive(app, steps)


def test_toggle_dark_switches_between_the_brands_themes_and_tells():
    app = Told()

    async def steps(pilot: Pilot[Any]) -> None:
        await pilot.press("d")
        await pilot.pause()
        assert app.told == [LIGHT]
        await pilot.press("d")
        await pilot.pause()
        assert app.told == [LIGHT, DARK]

    drive(app, steps)


@pytest.mark.parametrize("first", ["dark", "light"])
def test_the_start_and_the_tools_own_changes_arent_told(first: str):
    app = Told(look_theme=first)

    async def steps(pilot: Pilot[Any]) -> None:
        for theme in ("plume-light", "plume-dark", "plume-light"):
            await switch(pilot, theme)
        assert app.told == []

    drive(app, steps)


def test_an_app_that_doesnt_ask_isnt_told():
    async def steps(pilot: Pilot[Any]) -> None:
        await pilot.app.run_action("toggle_dark")
        assert pilot.app.theme == "plume-light"

    drive(Plume(), steps)
