"""The shared look, on two made-up tools' apps, run by Textual's own test harness."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from collections.abc import Awaitable, Callable, Iterable
from pathlib import Path
from typing import Any, ClassVar

import pytest
from textual.app import App, ComposeResult
from textual.binding import BindingType
from textual.color import Color
from textual.geometry import Region
from textual.pilot import Pilot
from textual.theme import ThemeProvider
from textual.widget import Widget
from textual.widgets import Footer, Static

from catkit_py.tui import Brand, LookApp


class Look(LookApp[None]):
    """What the made-up tools share, each with a brand of its own."""

    BINDINGS: ClassVar[list[BindingType]] = [("a", "bell", "Ring")]

    def compose(self) -> ComposeResult:
        yield Static("text")
        yield Footer()


class Plume(Look):
    BRAND = Brand("plume", glyph="▲", accent="#c678dd", accent_light="#7a2e91")


class Quartz(Look):
    BRAND = Brand("quartz", glyph="◆", accent="#7fbf4d", accent_light="#3b6614")


BOTH = pytest.mark.parametrize("tool", [Plume, Quartz])


def drive(app: App[Any], steps: Callable[[Pilot[Any]], Awaitable[None]]) -> None:
    async def run() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            await steps(pilot)

    asyncio.run(run())


async def switch(pilot: Pilot[Any], theme: str) -> None:
    pilot.app.theme = theme
    await pilot.pause()


def drawn(widget: Widget, text: str) -> tuple[str, str]:
    """The colour of `text`, and the one behind it, as the terminal gets them."""
    for strip in widget.render_lines(Region(0, 0, *widget.size)):
        at = strip.text.find(text)
        if at >= 0:
            styles = {s.style for s in strip.crop(at, at + len(text)) if s.text.strip()}
            assert len(styles) == 1, f"{text!r} is in several styles"
            style = styles.pop()
            assert style
            assert style.color
            assert style.bgcolor
            return hexed(style.color.name), hexed(style.bgcolor.name)
    raise AssertionError(f"{text!r} isn't drawn")


def hexed(color: str) -> str:
    return Color.parse(color).hex.lower()


def public(names: Iterable[str]) -> set[str]:
    return {name for name in names if not name.startswith("_")}


@BOTH
def test_it_offers_its_brands_themes_and_starts_in_the_dark_one(tool: type[Look]):
    name = tool.BRAND.name

    async def steps(pilot: Pilot[Any]) -> None:
        app = pilot.app
        assert app.theme == f"{name}-dark"
        palette = ThemeProvider(app.screen)
        assert [offered for offered, _ in palette.commands] == [f"{name}-dark", f"{name}-light"]
        await switch(pilot, f"{name}-light")
        assert not app.current_theme.dark
        assert app.screen.styles.background == Color.parse("#e0e0e0")

    drive(tool(), steps)


@pytest.mark.parametrize("asked", ["nord", "textual-ansi", "no-such-theme"])
def test_it_starts_in_the_dark_theme_whatever_the_environment_says(asked: str):
    # Textual reads the variable when it is imported.
    code = "from tests.test_tui import Plume; app = Plume(); print(app.theme, app.ansi_color)"
    env = {**os.environ, "TEXTUAL_THEME": asked}
    top = Path(__file__).parents[1]
    ran = subprocess.run(
        [sys.executable, "-c", code], cwd=top, env=env, capture_output=True, text=True, check=True
    )
    assert ran.stdout.split() == ["plume-dark", "None"]


@BOTH
def test_the_footer_has_the_accent_on_a_quiet_background(tool: type[Look]):
    brand = tool.BRAND

    async def steps(pilot: Pilot[Any]) -> None:
        # 4% of the text's colour, mixed into the background's.
        for theme, accent, bar in (
            ("dark", brand.accent, "#1a1a1a"),
            ("light", brand.accent_light, "#d8d8d8"),
        ):
            await switch(pilot, f"{brand.name}-{theme}")
            key = pilot.app.query("FooterKey").first()
            assert drawn(key, "a") == (accent, bar)
            assert drawn(key, "Ring")[1] == bar

    drive(tool(), steps)


def test_a_tools_stylesheet_can_use_the_accent_from_the_start():
    class Styled(Plume):
        CSS = "Static { color: $accent; }"

    async def steps(pilot: Pilot[Any]) -> None:
        text = pilot.app.query_one(Static)
        assert drawn(text, "text")[0] == Styled.BRAND.accent
        await switch(pilot, "plume-light")
        assert drawn(text, "text")[0] == Styled.BRAND.accent_light

    drive(Styled(), steps)


def test_it_takes_what_app_takes():
    assert Plume(ansi_color=False, watch_css=False).ansi_color is False


def test_it_adds_only_its_documented_names_to_app():
    # A tool's app has many names of its own, which these could clash with.
    class Bare(LookApp[None]):
        BRAND = Plume.BRAND

    ours, textuals = Bare(), App()
    assert public(dir(ours)) - public(dir(textuals)) == {"BRAND"}
    private = {n for n in set(dir(ours)) - set(dir(textuals)) if n.startswith("_")}
    assert {n for n in private if not n.startswith(("_look_", "__"))} == set()


def test_the_rest_of_catkit_py_works_without_textual():
    code = """
import importlib, pkgutil, sys, catkit_py
for module in pkgutil.iter_modules(catkit_py.__path__):
    if module.name != "tui":
        importlib.import_module(f"catkit_py.{module.name}")
        print(module.name)
assert not {"catkit_py.tui", "textual", "rich"} & set(sys.modules)
"""
    ran = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert ran.stdout.split() == ["notice", "selfupgrade"]
