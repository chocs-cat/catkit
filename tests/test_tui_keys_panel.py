"""`KeysPanel`, for a made-up tool: what it lists, scrolled and closed."""

from __future__ import annotations

from typing import Any

import pytest
from textual.binding import Binding, BindingType
from textual.pilot import Pilot
from textual.widgets import Static

from catkit_py.tui import KeyHints, KeysPanel
from tests.test_tui import Plume, drive, wait_for
from tests.test_tui_hints import click
from tests.test_tui_stylesheet import shown, text_of

BINDINGS: list[BindingType] = [
    Binding("enter,o", "open", "Open", tooltip="Open the project [b]here[/b], or in [a new tab"),
    ("a", "add", "Add agent"),
    Binding("K", "move(-1)", "Up", group=Binding.Group("Move")),
    Binding("ctrl+up", "move(-1)", "Up", tooltip="Move it up"),
    Binding("s", "stop", "Stop", show=False),
    Binding("x", "loose", "Loose", show=False),
    ("question_mark", "keys", "Keys"),
]
GROUPS = {
    "Projects": ("open", "move(-1)", "no_such_action"),
    "Nothing": ("move",),
    "Agents": ("add", "stop", "open"),
}
EXTRA = {"Mouse [": (("double click", "Open [it]"),), "Empty": ()}
OPEN = "⏎, o          Open the project [b]here[/b], or in [a new tab"
LISTED = [
    "Projects",
    OPEN,
    "K, ^↑         Move it up",
    "",
    "Agents",
    "a             Add agent",
    "s             Stop",
    OPEN,
    "",
    "Mouse [",
    "double click  Open [it]",
    "",
    "Other",
    "x             Loose",
    "?             Keys",
]


async def show(pilot: Pilot[Any], panel: KeysPanel) -> list[None]:
    """Opens the panel. The list gets its answer."""
    answers: list[None] = []
    await pilot.app.push_screen(panel, answers.append)
    await pilot.pause()
    return answers


def listed(panel: KeysPanel) -> list[str]:
    return [line.rstrip() for line in text_of(panel.query_one(".body").query_one(Static))]


def test_it_lists_every_binding_under_its_headings_and_the_rest_last():
    async def steps(pilot: Pilot[Any]) -> None:
        panel = KeysPanel(BINDINGS, GROUPS, EXTRA)
        await show(pilot, panel)
        assert listed(panel) == LISTED
        assert " Keys " in text_of(panel.query_one(".dialog"))[0]
        table = panel.query_one(".body").query_one(Static)
        heading = table.render_lines(table.size.region)[0]
        lined = [part.text for part in heading if part.style and part.style.underline]
        assert lined == ["Projects"]

    drive(Plume(), steps, size=(100, 40))


def test_keys_shown_alike_are_there_once():
    async def steps(pilot: Pilot[Any]) -> None:
        panel = KeysPanel([Binding("j,down", "down", "Down", key_display="j")], {})
        await show(pilot, panel)
        assert listed(panel) == ["Other", "j      Down"]

    drive(Plume(), steps)


def test_extra_can_be_left_out_and_there_is_no_heading_without_keys():
    async def steps(pilot: Pilot[Any]) -> None:
        panel = KeysPanel(BINDINGS[1:2], {"Agents": ["add"], "None": []})
        await show(pilot, panel)
        assert listed(panel) == ["Agents", "a       Add agent"]

    drive(Plume(), steps)


@pytest.mark.parametrize("size", [(80, 24), (100, 20)])
def test_too_long_for_the_terminal_it_scrolls_to_its_last_line(size: tuple[int, int]):
    async def steps(pilot: Pilot[Any]) -> None:
        pilot.app.animation_level = "none"
        long = [Binding("j", f"more({number})", f"More {number}") for number in range(30)]
        panel = KeysPanel([*BINDINGS, *long], GROUPS, EXTRA)
        await show(pilot, panel)
        dialog, body = panel.query_one(".dialog"), panel.query_one(".body")

        def on_screen() -> str:
            return "\n".join(strip.text for strip in panel._compositor.render_strips())

        assert "Projects" in on_screen()
        assert "More 29" not in on_screen()
        await pilot.press("down")
        assert body.scroll_y == 1
        await pilot.press("end")
        await wait_for(pilot, lambda: "More 29" in on_screen())
        assert " Keys " in on_screen()
        assert "↑/↓: scroll   esc: close" in on_screen()
        assert shown(pilot, panel.query_one(KeyHints))
        assert panel.region.contains_region(dialog.region)

    drive(Plume(), steps, size=size)


def test_more_keys_than_fit_beside_the_text_wrap():
    async def steps(pilot: Pilot[Any]) -> None:
        many = Binding(",".join(f"ctrl+f{n}" for n in range(1, 25)), "many", "word " * 20)
        panel = KeysPanel([many], {})
        await show(pilot, panel)
        text = " ".join(listed(panel))
        assert all(f"^f{n}" in text for n in range(1, 25))
        assert text.count("word") == 20

    drive(Plume(), steps, size=(80, 40))


@pytest.mark.parametrize("key", ["escape", "question_mark", "q", "a click"])
def test_each_of_its_keys_closes_it(key: str):
    async def steps(pilot: Pilot[Any]) -> None:
        panel = KeysPanel(BINDINGS, GROUPS)
        answers = await show(pilot, panel)
        if key == "a click":
            await click(pilot, panel.query_one(KeyHints), "esc: close")
        else:
            await pilot.press(key)
        await wait_for(pilot, lambda: answers == [None])
        assert pilot.app.screen is not panel

    drive(Plume(), steps)


def test_nothing_in_it_has_an_id_that_a_tools_stylesheet_could_mean():
    async def steps(pilot: Pilot[Any]) -> None:
        panel = KeysPanel(BINDINGS, GROUPS)
        await show(pilot, panel)
        assert not [widget.id for widget in panel.query(".dialog, .dialog *") if widget.id]

    drive(Plume(), steps)


def test_it_takes_what_any_screen_takes():
    panel = KeysPanel([], {}, name="n", id="i", classes="a b")
    assert (panel.name, panel.id) == ("n", "i")
    assert panel.has_class("a", "b")
