"""`FixedHeader`, on two made-up tools: as drawn, and when clicked."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from textual.app import App, ComposeResult
from textual.command import CommandPalette
from textual.content import Content
from textual.geometry import Region
from textual.pilot import Pilot
from textual.widget import Widget
from textual.widgets import Footer, Header, Static
from textual.widgets._footer import FooterKey

from catkit_py.tui import FixedHeader, KeysBar, KeysPanel, LookApp
from tests.test_tui import Plume, Quartz, drawn, drive, hexed, switch, wait_for


class Headed(LookApp[None]):
    BRAND = Plume.BRAND
    TITLE = "plume"

    def compose(self) -> ComposeResult:
        yield FixedHeader()
        yield Static("text")
        yield Footer()


class HeadedToo(Headed):
    BRAND = Quartz.BRAND
    TITLE = "quartz"


def title(app: App[Any]) -> Widget:
    return app.query_one("HeaderTitle")


def line(app: App[Any]) -> str:
    """The header's title, as drawn."""
    (strip,) = title(app).render_lines(Region(0, 0, *title(app).outer_size))
    return strip.text


@pytest.mark.parametrize("tool", [Headed, HeadedToo])
def test_it_is_the_glyph_in_the_accent_then_the_title(tool: type[Headed]):
    brand = tool.BRAND

    async def steps(pilot: Pilot[Any]) -> None:
        app = pilot.app
        for theme in ("dark", "light"):
            await switch(pilot, f"{brand.name}-{theme}")
            # The brand's, but for what Textual rounds off when it makes $accent.
            accent = hexed(app.theme_variables["accent"])
            footer = drawn(app.query("FooterKey").first(), "^p")[1]
            assert line(app).strip() == f"{brand.glyph} {brand.name}"
            assert drawn(title(app), brand.glyph) == (accent, footer)
            text, behind = drawn(title(app), brand.name)
            assert text != accent
            assert behind == footer

    drive(tool(), steps)


@pytest.mark.parametrize("width", [80, 100, 140])
def test_the_title_is_in_the_middle_of_the_whole_line(width: int):
    async def steps(pilot: Pilot[Any]) -> None:
        drawn_line = line(pilot.app)
        assert len(drawn_line) == width
        left = len(drawn_line) - len(drawn_line.lstrip())
        right = len(drawn_line) - len(drawn_line.rstrip())
        assert abs(left - right) <= 1

    drive(Headed(), steps, size=(width, 24))


def test_a_click_changes_nothing_and_the_palettes_key_still_works():
    async def steps(pilot: Pilot[Any]) -> None:
        app = pilot.app
        header, before = app.query_one(FixedHeader), line(app)
        for x in (0, 3, 40, 72, 79):
            await pilot.click(offset=(x, 0))
            await pilot.pause()
            assert not isinstance(app.screen, CommandPalette)
            assert header.region == Region(0, 0, 80, 1)
            assert app.query_one(Static).region.y == 1
            assert line(app) == before
        await pilot.press("ctrl+p")
        await pilot.pause()
        assert isinstance(app.screen, CommandPalette)

    drive(Headed(), steps, size=(80, 24))


def test_the_title_follows_the_apps():
    async def steps(pilot: Pilot[Any]) -> None:
        app = pilot.app
        app.title = "[b]renamed[/b]"
        await pilot.pause()
        assert line(app).strip() == "▲ [b]renamed[/b]"
        app.sub_title = "2 agents"
        await pilot.pause()
        assert line(app).strip() == "▲ [b]renamed[/b] — 2 agents"

    drive(Headed(), steps)


def test_the_app_can_format_its_title():
    class Formatted(Headed):
        def format_title(self, title: str, sub_title: str) -> Content:
            return Content(f"{title} / {sub_title}")

    async def steps(pilot: Pilot[Any]) -> None:
        pilot.app.sub_title = "home"
        await pilot.pause()
        assert line(pilot.app).strip() == "▲ plume / home"

    drive(Formatted(), steps)


def test_it_takes_what_any_widget_takes():
    header = FixedHeader(name="n", id="i", classes="a b")
    assert (header.name, header.id, header.classes) == ("n", "i", {"a", "b"})


def test_textuals_own_header_keeps_its_parts():
    class Theirs(Headed):
        def compose(self) -> ComposeResult:
            yield Header()

    async def steps(pilot: Pilot[Any]) -> None:
        assert pilot.app.query_one("HeaderIcon").display
        assert pilot.app.query_one("HeaderClockSpace").display

    drive(Theirs(), steps)


def bar_keys(app: App[Any]) -> list[str]:
    return [key.description for key in app.query_one(KeysBar).query(FooterKey)]


def test_the_readmes_example_runs(monkeypatch: pytest.MonkeyPatch):
    readme = (Path(__file__).parents[1] / "README.md").read_text()
    (example,) = [
        block
        for block in re.findall(r"```python\n(.*?)```", readme, re.DOTALL)
        if "from catkit_py.tui import" in block
    ]
    ran = []

    async def steps(pilot: Pilot[Any]) -> None:
        app = pilot.app
        assert line(app).strip() == "▲ mytool"
        failed = app.query_one("#failed", Static)
        drawn(failed, "✗ 1 failed")
        await wait_for(pilot, lambda: bar_keys(app) == ["Retry", "Keys", "Quit"])
        await pilot.press("r")
        await wait_for(pilot, lambda: bar_keys(app) == ["Keys", "Quit"])
        drawn(failed, "✓ 1 retried")
        await pilot.press("question_mark")
        await wait_for(pilot, lambda: isinstance(app.screen, KeysPanel))
        ran.append(app)

    monkeypatch.setattr(LookApp, "run", lambda app: drive(app, steps))
    exec(compile(example, "README.md", "exec"), {"__name__": "readme"})
    assert ran
