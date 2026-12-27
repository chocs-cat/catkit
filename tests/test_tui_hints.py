"""`KeyHints`, in a made-up tool's dialogs: where it lands, as drawn, and clicked."""

from __future__ import annotations

from typing import Any

import pytest
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.pilot import Pilot
from textual.screen import ModalScreen
from textual.widget import Widget
from textual.widgets import Button, Label, Static

from catkit_py.tui import KeyHints
from tests.test_tui import Plume, drive
from tests.test_tui_stylesheet import SIZES, inside, shown, text_of

HINTS = (("[b]y[/b] close", "answer('yes', 2)"), ("↑/↓: scroll", ""), ("esc: cancel", "cancel"))
LINE = "y close   ↑/↓: scroll   esc: cancel"


class Question(ModalScreen[None]):
    """It notes what its hints run."""

    def __init__(self, *hints: tuple[str, str], lines: int = 3, foot: bool = False) -> None:
        super().__init__()
        self.hints, self.lines, self.foot = hints or HINTS, lines, foot
        self.ran: list[object] = []

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog form" if self.foot else "dialog"):
            yield Label("Close it?", classes="title")
            with Vertical(classes="body"):
                yield Static("\n".join(["line"] * self.lines))
            if self.foot:
                with Horizontal(classes="foot"):
                    yield Button("Save")
                    yield Button("Cancel")
                    yield KeyHints(*self.hints, classes="dim")
            else:
                yield KeyHints(*self.hints)

    def action_answer(self, word: str, number: int) -> None:
        self.ran.append((word, number))

    def action_cancel(self) -> None:
        self.ran.append("cancel")


async def ask(pilot: Pilot[Any], question: Question) -> KeyHints:
    await pilot.app.push_screen(question)
    await pilot.pause()
    return question.query_one(KeyHints)


async def click(pilot: Pilot[Any], hints: KeyHints, text: str, button: int = 1) -> None:
    """Clicks the middle of the text, where it is drawn."""
    y, line = next((y, line) for y, line in enumerate(text_of(hints)) if text in line)
    assert await pilot.click(hints, offset=(line.index(text) + len(text) // 2, y), button=button)
    await pilot.pause()


@pytest.mark.parametrize("button", [1, 3])
@pytest.mark.parametrize("foot", [False, True])
def test_a_click_on_a_hint_runs_its_action_once(foot: bool, button: int):
    async def steps(pilot: Pilot[Any]) -> None:
        question = Question(foot=foot)
        hints = await ask(pilot, question)
        await click(pilot, hints, "y close", button)
        assert question.ran == [("yes", 2)]
        await click(pilot, hints, "cancel", button)  # in a foot, "esc:" is on the line above
        assert question.ran == [("yes", 2), "cancel"]

    drive(Plume(), steps)


def test_a_click_beside_the_hints_or_on_one_without_an_action_runs_nothing():
    async def steps(pilot: Pilot[Any]) -> None:
        question = Question()
        hints = await ask(pilot, question)
        await click(pilot, hints, "scroll")
        for x in (LINE.index("   "), LINE.index("   ") + 2, len(LINE), hints.region.width - 1):
            await pilot.click(hints, offset=(x, 0))
            await pilot.pause()
        assert question.ran == []

    drive(Plume(), steps)


def test_show_replaces_the_hints_and_what_they_run():
    async def steps(pilot: Pilot[Any]) -> None:
        question = Question()
        hints = await ask(pilot, question)
        dialog = question.query_one(".dialog")
        before = dialog.region
        hints.show(("enter: go on", "answer('on', 1)"))
        await pilot.pause()
        assert text_of(hints)[0].rstrip() == "enter: go on"
        await click(pilot, hints, "enter: go on")
        assert question.ran == [("on", 1)]
        hints.show()
        await pilot.pause()
        assert text_of(hints)[0].strip() == ""
        assert dialog.region == before
        await pilot.click(hints, offset=(2, 0))
        await pilot.pause()
        assert question.ran == [("on", 1)]

    drive(Plume(), steps)


@SIZES
@pytest.mark.parametrize("lines", [3, 60])
def test_in_a_dialog_the_hints_stay_in_view_under_the_body(size: tuple[int, int], lines: int):
    async def steps(pilot: Pilot[Any]) -> None:
        question = Question(lines=lines)
        hints = await ask(pilot, question)
        dialog, body = question.query_one(".dialog"), question.query_one(".body")
        assert text_of(hints) == [LINE.ljust(hints.region.width)]
        assert shown(pilot, hints)
        assert inside(dialog).contains_region(hints.region)
        assert hints.region.y == body.region.bottom + 1
        assert hints.region.x == body.region.x
        assert body.max_scroll_y == max(0, lines - body.region.height)
        body.scroll_end(animate=False)
        await pilot.pause()
        assert shown(pilot, hints)

    drive(Plume(), steps, size=size)


@SIZES
@pytest.mark.parametrize("lines", [3, 60])
def test_in_a_foot_the_hints_are_beside_the_buttons(size: tuple[int, int], lines: int):
    async def steps(pilot: Pilot[Any]) -> None:
        question = Question(("ctrl+s: save", ""), ("esc: cancel", ""), lines=lines, foot=True)
        hints = await ask(pilot, question)
        save, cancel = question.query(Button)
        assert [line.rstrip() for line in text_of(hints)] == ["ctrl+s: save   esc: cancel"]
        assert hints.region.x == cancel.region.right + 1
        assert hints.region.y == cancel.region.y + 1
        for widget in (save, cancel, hints):
            assert shown(pilot, widget)

    drive(Plume(), steps, size=size)


class Foot(ModalScreen[None]):
    """An editor's dialog, whose foot holds buttons and hints as asked for."""

    def __init__(self, row: bool = False, beside: str = "") -> None:
        super().__init__()
        self.row, self.beside = row, beside
        self.ran: list[str] = []

    def compose(self) -> ComposeResult:
        parts: list[Widget] = [Button("Save"), Button("Cancel")]
        if self.beside:
            parts.append(Label(self.beside, classes="hint"))
        parts.append(KeyHints(("ctrl+s: preview", "note('save')"), ("esc: cancel", "note('no')")))
        with Vertical(classes="dialog form"):
            yield Label("Edit", classes="title")
            yield Static("line", classes="body")
            if self.row:
                with Vertical(classes="foot"):
                    yield Label("not a number", id="error")
                    yield Horizontal(*parts, classes="row")
            else:
                yield Horizontal(*parts, classes="foot")

    def action_note(self, word: str) -> None:
        self.ran.append(word)


@pytest.mark.parametrize("row", [False, True])
@pytest.mark.parametrize(
    ("size", "lines"),
    [
        ((60, 24), ["ctrl+s: preview", "esc: cancel"]),
        ((80, 24), ["ctrl+s: preview   esc: cancel"]),
        ((100, 30), ["ctrl+s: preview   esc: cancel"]),
    ],
)
def test_in_a_foot_hints_wrap_in_the_room_the_buttons_leave(
    size: tuple[int, int], lines: list[str], row: bool
):
    async def steps(pilot: Pilot[Any]) -> None:
        screen = Foot(row)
        await pilot.app.push_screen(screen)
        await pilot.pause()
        hints, (save, cancel) = screen.query_one(KeyHints), screen.query(Button)
        assert [line.strip() for line in text_of(hints)] == lines
        assert hints.region.offset == (cancel.region.right + 1, cancel.region.y + 1)
        for widget in (save, cancel, hints):
            assert shown(pilot, widget)
        await click(pilot, hints, "ctrl+s: preview")
        await click(pilot, hints, "esc: cancel")
        assert screen.ran == ["save", "no"]

    drive(Plume(), steps, size=size)


@pytest.mark.parametrize("row", [False, True])
@pytest.mark.parametrize("size", [(60, 24), (80, 24), (100, 30)])
def test_in_a_foot_a_hint_and_key_hints_share_the_room(size: tuple[int, int], row: bool):
    async def steps(pilot: Pilot[Any]) -> None:
        screen = Foot(row, beside="in the settings")
        await pilot.app.push_screen(screen)
        await pilot.pause()
        for widget, text in (
            (screen.query_one(".hint"), "in the settings"),
            (screen.query_one(KeyHints), "ctrl+s: preview esc: cancel"),
        ):
            assert shown(pilot, widget)
            assert " ".join(" ".join(text_of(widget)).split()) == text

    drive(Plume(), steps, size=size)


def test_hints_too_long_for_the_line_wrap():
    async def steps(pilot: Pilot[Any]) -> None:
        many = [(f"{number}: choose", f"answer('n', {number})") for number in range(10)]
        question = Question(*many, lines=60)
        hints = await ask(pilot, question)
        assert hints.region.height == 2
        assert shown(pilot, hints)
        await click(pilot, hints, "9: choose")
        assert question.ran == [("n", 9)]

    drive(Plume(), steps, size=(80, 24))


def test_outside_a_dialog_the_hints_are_as_wide_as_their_text():
    class Loose(Plume):
        def compose(self) -> ComposeResult:
            yield KeyHints(*HINTS)
            yield Static("below", id="below")
            yield KeyHints(("word " * 40, ""), id="long")

    async def steps(pilot: Pilot[Any]) -> None:
        hints = pilot.app.query(KeyHints).first()
        assert hints.region.size == (len(LINE), 1)
        assert pilot.app.query_one("#below").region.y == 1
        assert pilot.app.query_one("#long").region.right <= 80
        assert pilot.app.query_one("#long").region.height == 3

    drive(Loose(), steps, size=(80, 24))


def test_hints_dont_look_like_links_and_dim_makes_them_quieter():
    async def steps(pilot: Pilot[Any]) -> None:
        for foot in (False, True):  # only the one in the foot is dim
            hints = await ask(pilot, Question(foot=foot))
            assert not hints.visual_style.underline
            strips = hints.render_lines(hints.size.region)
            styles = [p.style for strip in strips for p in strip if p.text.strip() and p.style]
            assert not any(style.underline for style in styles)
            assert hints.visual_style.dim == (foot or None)

    drive(Plume(), steps)


def test_it_takes_what_any_widget_takes():
    hints = KeyHints(name="n", id="i", classes="a b")
    assert (hints.name, hints.id, hints.classes) == ("n", "i", {"a", "b"})
