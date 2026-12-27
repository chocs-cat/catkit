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
from rich.cells import cell_len
from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import BindingType
from textual.color import Color
from textual.geometry import Region
from textual.pilot import Pilot
from textual.theme import ThemeProvider
from textual.widget import Widget
from textual.widgets import DataTable, Footer, RichLog, Static

from catkit_py.tui import GLYPHS, STYLES, Brand, LookApp, status

WORDS = ["ok", "warn", "error", "busy", "muted"]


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


def drive(app: App[Any], steps: Callable[[Pilot[Any]], Awaitable[None]], **how: Any) -> None:
    """Runs the app and takes the steps. `how` is for `run_test`, such as a `size`."""

    async def run() -> None:
        async with app.run_test(**how) as pilot:
            await pilot.pause()
            await steps(pilot)

    asyncio.run(run())


async def wait_for(pilot: Pilot[Any], wanted: Callable[[], bool]) -> None:
    """Until it is as wanted, for what takes more than one round of messages."""
    async with asyncio.timeout(10):
        while not wanted():
            await pilot.pause()


async def switch(pilot: Pilot[Any], theme: str) -> None:
    pilot.app.theme = theme
    await pilot.pause()


def drawn(widget: Widget, text: str) -> tuple[str, str]:
    """The colour of `text`, and the one behind it, as the terminal gets them."""
    for strip in widget.render_lines(Region(0, 0, *widget.outer_size)):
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
    assert public(dir(ours)) - public(dir(textuals)) == {"BRAND", "look_theme_picked"}
    # Where Textual keeps the value of an attribute of its own isn't a new name.
    kept = {f"_reactive_{name}" for name in dir(textuals)}
    private = {n for n in dir(ours) if n.startswith("_")} - set(dir(textuals)) - kept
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


class Statuses(Plume):
    """Every status, everywhere a tool puts one. It does nothing on a theme change."""

    CSS = "RichLog { height: 6; } " + " ".join(
        f"#css-{word} {{ color: $status-{word}; }}" for word in WORDS
    )

    def compose(self) -> ComposeResult:
        for word in WORDS:
            yield Static(status(word, f"whole {word}"), id=f"whole-{word}")
            part = Text.assemble("plain ", (f"part {word}", STYLES[word]))
            yield Static(part, id=f"part-{word}")
            yield Static(f"css {word}", id=f"css-{word}")
        yield DataTable()
        yield RichLog()

    def on_mount(self) -> None:
        table = self.query_one(DataTable)
        table.add_column("State")
        table.add_row("under the cursor, whose colours win")
        for word in WORDS:
            table.add_row(status(word, f"cell {word}"))
            self.query_one(RichLog).write(status(word, f"line {word}"))


@pytest.mark.parametrize("word", WORDS)
def test_a_status_follows_the_theme_by_itself(word: str):
    async def steps(pilot: Pilot[Any]) -> None:
        app = pilot.app

        def colours() -> dict[str, str]:
            places: dict[str, Widget] = {
                "cell": app.query_one(DataTable),
                "line": app.query_one(RichLog),
                **{n: app.query_one(f"#{n}-{word}") for n in ("whole", "part", "css")},
            }
            return {n: drawn(widget, f"{n} {word}")[0] for n, widget in places.items()}

        shades = []
        for theme in ("plume-dark", "plume-light", "plume-dark"):
            await switch(pilot, theme)
            shade = app.theme_variables[f"status-{word}"].lower()
            assert colours() == dict.fromkeys(("cell", "line", "whole", "part", "css"), shade)
            shades.append(shade)
        assert shades[0] != shades[1]

    drive(Statuses(), steps)


def test_a_status_is_its_glyph_then_its_text():
    assert status("ok", "[b]done[/b]").plain == "✓ [b]done[/b]"
    assert status("ok").plain == "✓"
    assert status("muted", "exited", glyph="●").plain == "● exited"
    assert set(GLYPHS) == set(STYLES) == set(WORDS)
    assert {cell_len(glyph) for glyph in GLYPHS.values()} == {1}


@pytest.mark.parametrize("kind", ["dark", "light"])
def test_the_statuses_can_be_read(kind: str):
    app = Plume()
    app.theme = f"plume-{kind}"
    colours = app.get_css_variables()
    for word in WORDS:
        for behind in ("background", "surface", "footer-background"):
            text, back = (luminance(colours[name]) for name in (f"status-{word}", behind))
            ratio = (max(text, back) + 0.05) / (min(text, back) + 0.05)
            assert ratio >= 4.5, f"{word} on {behind}: {ratio:.2f}"


def luminance(color: str) -> float:
    """WCAG 2's relative luminance."""
    channels = [
        c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
        for c in Color.parse(color).normalized
    ]
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]
