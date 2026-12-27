"""Dialogs without a `body`, in a made-up tool: as tall as what they show, and clicked."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from textual.app import ComposeResult
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.layout import Layout
from textual.layouts.factory import LAYOUT_MAP, get_layout
from textual.layouts.vertical import VerticalLayout
from textual.pilot import Pilot
from textual.screen import ModalScreen
from textual.widget import Widget
from textual.widgets import Button, Label, Static

from catkit_py.tui import KeyHints
from tests.test_tui import Plume, drive
from tests.test_tui_hints import click
from tests.test_tui_stylesheet import inside, shown, text_of

SIZES = pytest.mark.parametrize("size", [(60, 12), (80, 24), (100, 30), (140, 40), (100, 20)])
LONG = "Close every agent in it, with what they are doing now? " * 3
# The dialog's border and padding, above and below.
EDGES = 4


class Short(ModalScreen[None]):
    """A title, and hints or a foot under it. It notes what its hints run."""

    def __init__(
        self,
        title: str = "Close it?",
        foot: bool = False,
        body: bool = False,
        box: Callable[..., Widget] = Vertical,
    ) -> None:
        super().__init__()
        self.question, self.foot, self.body, self.box = title, foot, body, box
        self.ran: list[str] = []

    def compose(self) -> ComposeResult:
        with self.box(classes="dialog form" if self.foot else "dialog"):
            yield Label(self.question, classes="title")
            if self.body:
                yield Static("one\ntwo", classes="body")
            if self.foot:
                with Horizontal(classes="foot"):
                    yield Label("a hint", classes="hint")
                    yield Button("Save")
            else:
                yield KeyHints(("y close", "answer('yes')"), ("n cancel", "answer('no')"))

    def action_answer(self, word: str) -> None:
        self.ran.append(word)


async def show(pilot: Pilot[Any], screen: Short) -> Widget:
    await pilot.app.push_screen(screen)
    await pilot.pause()
    return screen.query_one(".dialog")


def assert_in_view(pilot: Pilot[Any], dialog: Widget) -> None:
    for part in dialog.query("*"):
        assert shown(pilot, part), part
        assert inside(dialog).contains_region(part.region), part


@SIZES
@pytest.mark.parametrize("box", [Vertical, VerticalScroll, Container])
def test_a_title_and_hints_are_enough(size: tuple[int, int], box: Callable[..., Widget]):
    async def steps(pilot: Pilot[Any]) -> None:
        screen = Short(box=box)
        dialog = await show(pilot, screen)
        title, hints = screen.query_one(".title"), screen.query_one(KeyHints)
        assert_in_view(pilot, dialog)
        assert dialog.region.height == 7
        assert text_of(title)[0].startswith("Close it?")
        assert hints.region.y == title.region.bottom + 1
        await click(pilot, hints, "n cancel")
        assert screen.ran == ["no"]

    drive(Plume(), steps, size=size)


@SIZES
def test_a_title_that_wraps_has_all_its_lines(size: tuple[int, int]):
    async def steps(pilot: Pilot[Any]) -> None:
        screen = Short(LONG)
        dialog = await show(pilot, screen)
        title, hints = screen.query_one(".title"), screen.query_one(KeyHints)
        assert_in_view(pilot, dialog)
        assert title.region.height > 1
        assert " ".join(" ".join(text_of(title)).split()) == LONG.strip()
        assert dialog.region.height == title.region.height + 2 + EDGES
        await click(pilot, hints, "y close")
        assert screen.ran == ["yes"]

    drive(Plume(), steps, size=size)


@SIZES
@pytest.mark.parametrize("box", [Vertical, VerticalScroll, Container])
def test_a_title_and_a_foot_are_enough(size: tuple[int, int], box: Callable[..., Widget]):
    async def steps(pilot: Pilot[Any]) -> None:
        screen = Short(foot=True, box=box)
        dialog = await show(pilot, screen)
        title, foot = screen.query_one(".title"), screen.query_one(".foot")
        assert_in_view(pilot, dialog)
        assert foot.region.y == title.region.bottom + 1
        assert dialog.region.height == 1 + 1 + foot.region.height + EDGES

    drive(Plume(), steps, size=size)


def test_a_dialogs_height_follows_a_body_hidden_and_shown_again():
    async def steps(pilot: Pilot[Any]) -> None:
        screen = Short(body=True)
        dialog = await show(pilot, screen)
        body = screen.query_one(".body")
        heights = []
        for display in (True, False, True):
            body.display = display
            await pilot.pause()
            heights.append(dialog.region.height)
            assert shown(pilot, screen.query_one(".title"))
            assert shown(pilot, screen.query_one(KeyHints))
        assert heights == [10, 7, 10]

    drive(Plume(), steps)


def test_a_tools_own_layout_wins():
    class Tool(Plume):
        CSS = ".dialog { layout: horizontal; }"

    class Beside(ModalScreen[None]):
        def compose(self) -> ComposeResult:
            with Vertical(classes="dialog"):
                yield Label("left")
                yield Label("right")

    async def steps(pilot: Pilot[Any]) -> None:
        await pilot.app.push_screen(Beside())
        await pilot.pause()
        left, right = pilot.app.screen.query(Label)
        assert (right.region.x, right.region.y) == (left.region.right, left.region.y)

    drive(Tool(), steps)


def test_textuals_table_of_layouts_is_as_expected_and_keeps_its_own():
    # It isn't public. A stylesheet's `layout` is looked up in it by name.
    ours = {name for name in LAYOUT_MAP if name.startswith("look-")}
    assert len(ours) == 1
    assert all(isinstance(get_layout(name), VerticalLayout) for name in ours)
    assert LAYOUT_MAP["vertical"] is VerticalLayout
    for name in LAYOUT_MAP.keys() - ours:
        assert issubclass(LAYOUT_MAP[name], Layout)
        assert LAYOUT_MAP[name].__module__.startswith("textual.")
