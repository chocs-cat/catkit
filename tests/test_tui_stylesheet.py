"""The shared stylesheet, on a made-up tool: where its widgets land and what is drawn."""

from __future__ import annotations

from pathlib import Path
from typing import Any, ClassVar

import pytest
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.geometry import Region
from textual.pilot import Pilot
from textual.screen import ModalScreen
from textual.widget import Widget
from textual.widgets import Button, DataTable, Footer, Input, Label, Select, Static, Tabs, TextArea
from textual.widgets._footer import FooterKey

from tests.test_tui import Plume, drawn, drive, switch

ACCENT = Plume.BRAND.accent
SHORT = (100, 20)
# How wide a wide dialog is, by the terminal's columns.
WIDE = {60: 60, 80: 76, 84: 76, 85: 76, 100: 90, 119: 107, 120: 108, 140: 120, 200: 120}
SIZES = pytest.mark.parametrize("size", [(80, 24), (100, 30), (140, 40), SHORT])


def text_of(widget: Widget) -> list[str]:
    """The widget's lines as drawn, its border included."""
    return [strip.text for strip in widget.render_lines(Region(0, 0, *widget.outer_size))]


def shown(pilot: Pilot[Any], widget: Widget) -> bool:
    """Whether the whole widget is on the screen, with nothing cutting it off or over it."""
    screen, region = pilot.app.screen, widget.region
    corners = [(region.x, region.y), (region.right - 1, region.bottom - 1)]
    return screen.region.contains_region(region) and all(
        widget in screen.get_widget_at(*corner)[0].ancestors_with_self for corner in corners
    )


def inside(box: Widget) -> Region:
    """What the box's border leaves."""
    return box.region.shrink(box.styles.border.spacing)


class Form(Plume):
    """A screen without a header: a title bar, a form, and panes with lines between them."""

    def compose(self) -> ComposeResult:
        yield Static("Settings", classes="title-bar")
        with Horizontal(id="panes"):
            with VerticalScroll(classes="form", id="form"):
                yield Label("note " * 30, classes="note")
                yield Label("Projects", classes="section")
                for name, control in (
                    ("Folder", Input("~/Code")),
                    ("Sort by", Select([("name", 1)])),
                    ("Hidden", TextArea("node_modules")),
                ):
                    with Horizontal(classes="row"):
                        yield Label(name, classes="field")
                        yield control
                yield Label("hint " * 30, classes="hint")
                yield Label("Keys", classes="section")
                with Horizontal(classes="foot"):
                    yield Label("~/.config/plume.toml", classes="hint", id="file")
                    yield Button("Save")
                    yield Button("Cancel")
            with Vertical(id="side"):
                yield Static("beside", classes="divided-left")
                yield Static("below", classes="divided-top")
        yield Footer()

    CSS = "#form { width: 3fr; } #side { width: 1fr; } TextArea { height: 5; }"


@SIZES
def test_a_title_bar_is_one_line_with_the_footers_background(size: tuple[int, int]):
    async def steps(pilot: Pilot[Any]) -> None:
        bar = pilot.app.query_one(".title-bar")
        assert bar.region == Region(0, 0, size[0], 1)
        assert text_of(bar)[0].startswith(" Settings ")
        assert drawn(bar, "Settings")[1] == drawn(pilot.app.query("FooterKey").first(), "Ring")[1]

    drive(Form(), steps, size=size)


@SIZES
def test_a_form_lines_its_rows_up(size: tuple[int, int]):
    async def steps(pilot: Pilot[Any]) -> None:
        app = pilot.app
        form = app.query_one("#form")
        content = form.scrollable_content_region
        controls = [app.query_one(kind) for kind in (Input, Select, TextArea)]
        for control in controls:
            assert control.region.x == content.x + 18
            assert control.region.right == content.right
        for row, above in zip(app.query(".row"), app.query(".section, .row"), strict=False):
            assert row.region.y == above.region.bottom + 1
        # The label is level with the text in the control's box.
        field = app.query(".field").first()
        assert text_of(field)[1].startswith("Folder")
        assert field.region.y == controls[0].region.y

        note, hint = app.query_one(".note"), app.query(".hint").first()
        for text, x in ((note, content.x), (hint, content.x + 18)):
            assert (text.region.x, text.region.right) == (x, content.right)
            assert text.region.height > 1, "a long one wraps"
        section = app.query(".section").last()
        assert section.region.y == hint.region.bottom + 1
        assert section.region.width == content.width
        assert section.visual_style.bold
        muted = drawn(note, "note note")[0]
        assert muted == drawn(hint, "hint hint")[0]
        assert muted != drawn(field, "Folder")[0]

    drive(Form(), steps, size=size)


@SIZES
def test_in_a_forms_foot_a_hint_takes_the_room_the_buttons_leave(size: tuple[int, int]):
    async def steps(pilot: Pilot[Any]) -> None:
        app = pilot.app
        foot, hint = app.query_one(".foot"), app.query_one("#file")
        save, cancel = app.query(Button)
        assert set(text_of(foot)[0]) == {"─"}
        assert hint.region.x == foot.region.x + 1
        assert hint.region.right == save.region.x - 1
        assert save.region.right == cancel.region.x - 1
        assert cancel.region.right == foot.region.right - 1
        assert foot.region.bottom == cancel.region.bottom

    drive(Form(), steps, size=size)


@SIZES
def test_a_divided_pane_has_a_line_towards_its_neighbour(size: tuple[int, int]):
    async def steps(pilot: Pilot[Any]) -> None:
        beside = pilot.app.query_one(".divided-left")
        below = pilot.app.query_one(".divided-top")
        assert [line[:4] for line in text_of(beside)] == ["│ be"]
        line, text = text_of(below)
        assert set(line) == {"─"}
        assert text.startswith(" below ")

    drive(Form(), steps, size=size)


@pytest.mark.parametrize(
    ("size", "height", "left"),
    [
        ((80, 24), 1, 0),
        ((80, 30), 3, 0),
        ((100, 20), 1, 2),
        ((100, 30), 3, 2),
        ((119, 30), 3, 2),
        ((120, 29), 1, 3),
        ((140, 40), 3, 3),
    ],
)
def test_the_footers_room_goes_by_the_terminals_size(size: tuple[int, int], height: int, left: int):
    async def steps(pilot: Pilot[Any]) -> None:
        footer = pilot.app.query_one(Footer)
        key = pilot.app.query("FooterKey").first()
        assert footer.region == Region(0, size[1] - height, size[0], height)
        assert key.region.offset == (left, footer.region.y + height // 2)

    drive(Form(), steps, size=size)


def test_on_a_wide_terminal_only_the_keys_of_a_group_stay_together():
    class Keys(Plume):
        MOVE = Binding.Group("Move", compact=True)
        BINDINGS: ClassVar[list[BindingType]] = [
            Binding("k", "up", "Up", group=MOVE),
            Binding("j", "down", "Down", group=MOVE),
            Binding("b", "ring", "Beep"),
            Binding("c", "quit", "Quit"),
        ]

        def action_up(self) -> None: ...
        def action_down(self) -> None: ...
        def action_ring(self) -> None: ...

    async def steps(pilot: Pilot[Any]) -> None:
        at = {key.key: key.region for key in pilot.app.query(FooterKey)}
        assert at["j"].x == at["k"].right
        assert at["k"].x > at["a"].right + 2
        assert at["b"].x > at["j"].right + len("Move")
        assert at["c"].x == at["b"].right + 2

    drive(Keys(), steps, size=(140, 40))


def test_the_size_classes_follow_the_terminal():
    async def steps(pilot: Pilot[Any]) -> None:
        for size, classes in (
            ((99, 29), {"-narrow", "-short"}),
            ((100, 30), {"-medium", "-tall"}),
            ((120, 29), {"-wide", "-short"}),
        ):
            await pilot.resize_terminal(*size)
            await pilot.pause()
            assert pilot.app.screen.classes == classes

    drive(Form(), steps, size=(80, 24))


class Dialog(ModalScreen[None]):
    """A dialog with as many lines as asked for, and a foot when it is a form."""

    def __init__(self, lines: int, classes: str = "dialog") -> None:
        super().__init__()
        self.lines, self.box = lines, classes

    def compose(self) -> ComposeResult:
        with Vertical(classes=self.box):
            yield Label("Which one?", classes="title")
            with VerticalScroll(classes="body"):
                for number in range(self.lines):
                    yield Label(f"line {number}")
            if "form" in self.box:
                with Horizontal(classes="foot"):
                    yield Label("a hint", classes="hint")
                    yield Button("Save")


@SIZES
@pytest.mark.parametrize("box", ["dialog", "dialog wide", "dialog form"])
def test_a_dialog_is_as_tall_as_its_content_in_the_middle(size: tuple[int, int], box: str):
    async def steps(pilot: Pilot[Any]) -> None:
        await pilot.app.push_screen(Dialog(3, box))
        await pilot.pause()
        screen = pilot.app.screen
        dialog, body = screen.query_one(".dialog"), screen.query_one(".body")
        assert dialog.region.width == (WIDE[size[0]] if "wide" in box else 76)
        assert body.region.height == 3
        # Border, padding, title and the line under it; a foot has a line and a button.
        assert dialog.region.height == 3 + 6 + (4 if "form" in box else 0)
        left, top = dialog.region.offset
        assert abs(size[0] - dialog.region.right - left) <= 1
        assert abs(size[1] - dialog.region.bottom - top) <= 1
        assert drawn(dialog, "▀")[0] == ACCENT

    drive(Plume(), steps, size=size)


@SIZES
@pytest.mark.parametrize("box", ["dialog", "dialog wide", "dialog form"])
def test_a_dialog_too_tall_scrolls_only_its_body(size: tuple[int, int], box: str):
    async def steps(pilot: Pilot[Any]) -> None:
        pilot.app.animation_level = "none"
        await pilot.app.push_screen(Dialog(60, box))
        await pilot.pause()
        screen = pilot.app.screen
        dialog, body = screen.query_one(".dialog"), screen.query_one(".body")
        first, *_, last = body.query(Label)
        stay = [*screen.query(".title"), *screen.query(".foot"), *screen.query(".foot > *")]
        assert dialog.region.height == size[1] * 9 // 10
        assert screen.region.contains_region(dialog.region)
        assert shown(pilot, first)
        assert not shown(pilot, last)
        body.focus()
        await pilot.press("end")
        await pilot.pause()
        assert shown(pilot, last)
        assert not shown(pilot, first)
        for widget in stay:
            assert shown(pilot, widget)
            assert inside(dialog).contains_region(widget.region)
            assert not widget.region.overlaps(body.region)

    drive(Plume(), steps, size=size)


@pytest.mark.parametrize("box", ["dialog", "dialog wide"])
def test_a_dialog_fits_a_terminal_narrower_than_it(box: str):
    async def steps(pilot: Pilot[Any]) -> None:
        await pilot.app.push_screen(Dialog(3, box))
        await pilot.pause()
        assert pilot.app.screen.query_one(".dialog").region == Region(0, 7, 60, 9)

    drive(Plume(), steps, size=(60, 24))


@pytest.mark.parametrize("columns", WIDE)
def test_a_wide_dialog_is_never_narrower_than_a_plain_one(columns: int):
    async def steps(pilot: Pilot[Any]) -> None:
        for box, width in (("dialog", min(columns, 76)), ("dialog wide", WIDE[columns])):
            await pilot.app.push_screen(Dialog(3, box))
            await pilot.pause()
            assert pilot.app.screen.query_one(".dialog").region.width == width

    drive(Plume(), steps, size=(columns, 24))


def test_a_tools_own_limit_on_a_wide_dialog_wins():
    class Tool(Plume):
        CSS = ".dialog.wide { max-width: 100; }"

    async def steps(pilot: Pilot[Any]) -> None:
        await pilot.app.push_screen(Dialog(3, "dialog wide"))
        await pilot.pause()
        assert pilot.app.screen.query_one(".dialog").region.width == 100

    drive(Tool(), steps, size=(140, 40))


def test_a_body_scrolls_in_any_container():
    class Plain(ModalScreen[None]):
        def compose(self) -> ComposeResult:
            with Vertical(classes="dialog"), Vertical(classes="body"):
                yield Static("\n".join(["line"] * 60))
                yield Label("the last")

    async def steps(pilot: Pilot[Any]) -> None:
        await pilot.app.push_screen(Plain())
        await pilot.pause()
        body = pilot.app.screen.query_one(".body")
        body.scroll_end(animate=False)
        await pilot.pause()
        assert shown(pilot, body.query_one(Label))

    drive(Plume(), steps)


@SIZES
def test_a_message_on_a_modal_screen_is_at_the_top(size: tuple[int, int]):
    async def steps(pilot: Pilot[Any]) -> None:
        app = pilot.app
        await app.push_screen(Dialog(60, "dialog form"))
        app.notify("Saved")
        await pilot.pause()
        toast = app.screen.query("Toast").first()
        assert toast.region.y <= 1
        assert size[0] - 2 <= toast.region.right <= size[0]
        assert shown(pilot, toast)

    drive(Plume(), steps, size=size, notifications=True)


def test_a_message_elsewhere_stays_at_the_bottom():
    async def steps(pilot: Pilot[Any]) -> None:
        pilot.app.notify("Saved")
        await pilot.pause()
        assert pilot.app.screen.query("Toast").first().region.y > 12

    drive(Plume(), steps, notifications=True)


@pytest.mark.parametrize("where", ["CSS", "CSS_PATH"])
def test_a_tools_own_rule_wins_over_a_shared_one(where: str, tmp_path: Path):
    css = ".dialog { width: 40; } ModalScreen { align: left top; }"
    path = tmp_path / "tool.tcss"
    path.write_text(css)

    class Tool(Plume):
        CSS = css if where == "CSS" else ""
        CSS_PATH = path if where == "CSS_PATH" else None

    async def steps(pilot: Pilot[Any]) -> None:
        await pilot.app.push_screen(Dialog(3))
        await pilot.pause()
        dialog = pilot.app.screen.query_one(".dialog")
        assert dialog.region.offset == (0, 0)
        assert dialog.region.width == 40
        assert drawn(dialog, "▀")[0] == ACCENT, "the rest of the shared rule stands"

    drive(Tool(), steps)


def test_a_shared_rule_wins_over_a_widgets_default_css():
    class Box(Vertical):
        DEFAULT_CSS = "Box.dialog { width: 40; }"

    class Boxed(ModalScreen[None]):
        def compose(self) -> ComposeResult:
            yield Box(classes="dialog")

    async def steps(pilot: Pilot[Any]) -> None:
        await pilot.app.push_screen(Boxed())
        await pilot.pause()
        assert pilot.app.screen.query_one(Box).region.width == 76

    drive(Plume(), steps)


class Tabbed(Plume):
    def compose(self) -> ComposeResult:
        yield Tabs("Agents", "Projects")
        yield DataTable(cursor_type="row")

    def on_mount(self) -> None:
        table = self.query_one(DataTable)
        table.add_column("Name")
        table.add_row("selected")


@pytest.mark.parametrize(
    ("theme", "accent", "blue"),
    [
        ("plume-dark", ACCENT, "#0178d4"),
        ("plume-light", Plume.BRAND.accent_light, "#004578"),
    ],
)
def test_the_tabs_underline_has_the_accent_and_the_selection_stays_blue(
    theme: str, accent: str, blue: str
):
    async def steps(pilot: Pilot[Any]) -> None:
        app = pilot.app
        app.animation_level = "none"
        await switch(pilot, theme)
        app.query_one(Tabs).focus()
        await pilot.pause()
        assert drawn(app.query_one("Underline"), "━━━")[0] == accent
        assert drawn(app.query("Tab").first(), "Agents")[1] == blue
        app.query_one(DataTable).focus()
        await pilot.pause()
        assert drawn(app.query_one(DataTable), "selected")[1] == blue
        assert drawn(app.query_one("Underline"), "━━━")[0] == accent

    drive(Tabbed(), steps)
