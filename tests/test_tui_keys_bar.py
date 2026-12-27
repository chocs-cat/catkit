"""`KeysBar`, in a made-up tool with more keys than fit: as drawn, and when pressed."""

from __future__ import annotations

import inspect
from itertools import pairwise
from typing import Any, ClassVar

import pytest
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.pilot import Pilot
from textual.widgets import Input, Static
from textual.widgets._footer import FooterKey

from catkit_py.tui import BarKeys, KeysBar
from tests.test_tui import Plume, drive, wait_for
from tests.test_tui_stylesheet import text_of

MOVE = Binding.Group("Move", compact=True)
LEFT, RIGHT = ("open", "add"), ("keys", "quit_here")
USEFUL = ("stop", "archive", "move(-1)", "fold", "rename", "filter", "reveal")


class Tool(Plume):
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("enter,o", "open", "Open", tooltip="Open the [project"),
        ("a", "add", "Add agent"),
        Binding("s", "stop", "Stop", show=False),
        Binding("z", "archive", "Archive everything that is closed already"),
        Binding("K", "move(-1)", "Up", group=MOVE),
        # Equal to the other group, and not the same object.
        Binding("J", "move(1)", "Down", group=Binding.Group("Move", compact=True)),
        Binding("space", "fold", "Fold"),
        Binding("n", "rename", "名前を変える"),
        Binding("slash", "filter", "Filter"),
        Binding("ctrl+d", "scroll(1)", "Down", group=Binding.Group("Scroll")),
        Binding("ctrl+u", "scroll(-1)", "Up", group=Binding.Group("Scroll")),
        ("r", "reveal", "Reveal"),
        ("question_mark", "keys", "Keys"),
        ("q", "quit_here", "Quit"),
    ]

    def __init__(self, **shown: Any) -> None:
        super().__init__()
        self.shown = shown or {"left": LEFT, "useful": USEFUL, "right": RIGHT}
        self.asked = 0
        self.ran: list[str] = []

    def compose(self) -> ComposeResult:
        yield Input()
        yield Static("text")
        yield KeysBar(self.BINDINGS, self.keys)

    def keys(self) -> BarKeys:
        self.asked += 1
        return BarKeys(**self.shown)

    async def run_action(self, action: Any, *args: Any, **kwargs: Any) -> bool:
        self.ran.append(action)
        return True


def keys(pilot: Pilot[Any]) -> list[FooterKey]:
    return list(pilot.app.screen.query_one(KeysBar).query(FooterKey))


def line(pilot: Pilot[Any]) -> str:
    """The bar's keys, as drawn."""
    bar = pilot.app.screen.query_one(KeysBar)
    middle = bar.region.y + bar.region.height // 2
    strips = pilot.app.screen._compositor.render_strips()
    return strips[middle].text


async def until(pilot: Pilot[Any], text: str, spaces: int = 1) -> None:
    """Waits for the bar to be drawn so: it is empty for a moment at each redraw.

    In `text`, `|` stands between two entries, and `<>` for the room between the ends."""
    left, _, right = text.partition("<>")
    left, right = (end.strip().replace("|", " " * spaces) for end in (left, right))

    def as_wanted() -> bool:
        now = line(pilot).strip()
        return (
            now.startswith(left)
            and now.endswith(right)
            and (not now[len(left) : len(now) - len(right)].strip())
        )

    try:
        await wait_for(pilot, as_wanted)
    except TimeoutError:
        raise AssertionError(f"the bar is {line(pilot)!r}") from None


ENDS = "⏎ Open|a Add agent <> ? Keys|q Quit"
# The long one doesn't fit beside the others at 80 columns; shorter ones after it do.
AT = {
    80: "⏎ Open|a Add agent|s Stop|KJ Move|space Fold|n 名前を変える <> ? Keys|q Quit",
    100: "⏎ Open|a Add agent|s Stop|z Archive everything that is closed already|KJ Move"
    "<> ? Keys|q Quit",
    140: "⏎ Open|a Add agent|s Stop|z Archive everything that is closed already|KJ Move"
    "|space Fold|n 名前を変える <> ? Keys|q Quit",
}


def assert_whole(pilot: Pilot[Any]) -> None:
    """No key is cut off or over another, and the last one is at the right end."""
    bar, shown = pilot.app.query_one(KeysBar), keys(pilot)
    assert all(bar.content_region.contains_region(key.region) for key in shown)
    assert all(a.region.right <= b.region.x for a, b in pairwise(shown))
    assert shown[-1].region.right == bar.content_region.right
    for key in shown:
        assert text_of(key) == [f"{key.key_display} {key.description}".strip()]


@pytest.mark.parametrize("width", AT)
def test_the_ends_and_the_useful_keys_that_fit_are_shown_whole(width: int):
    async def steps(pilot: Pilot[Any]) -> None:
        await until(pilot, AT[width], spaces=3 if width >= 120 else 1)
        assert_whole(pilot)

    drive(Tool(), steps, size=(width, 24))


def test_a_resize_fits_the_keys_again():
    async def steps(pilot: Pilot[Any]) -> None:
        # At 119 columns there are 115 for the keys, 1 apart; at 120, 114, 3 apart.
        fold = AT[100].replace("KJ Move", "KJ Move|space Fold")
        for width, text, spaces in (
            (119, fold.replace("<>", "|/ Filter <>"), 1),
            (120, fold.replace("space Fold", "/ Filter "), 3),
            (119, fold.replace("<>", "|/ Filter <>"), 1),
            (80, AT[80], 1),
            (140, AT[140], 3),
            (36, ENDS, 1),
        ):
            await pilot.resize_terminal(width, 24)
            await until(pilot, text, spaces)
            assert_whole(pilot)

    drive(Tool(), steps, size=(100, 24))


def test_where_even_the_ends_dont_fit_the_bar_is_cut_at_its_right():
    async def steps(pilot: Pilot[Any]) -> None:
        await wait_for(pilot, lambda: line(pilot) == "⏎ Open a Add agent ?")

    drive(Tool(), steps, size=(20, 24))


def test_wide_characters_are_measured_as_they_are_drawn():
    async def steps(pilot: Pilot[Any]) -> None:
        # The ends take 16 columns, the gap 1 and the key 14.
        await until(pilot, "⏎ Open|n 名前を変える <> ? Keys")
        assert_whole(pilot)
        await pilot.resize_terminal(27, 24)
        await until(pilot, "⏎ Open <> ? Keys")

    drive(Tool(left=["open"], useful=["rename"], right=["keys"]), steps, size=(28, 24))


def test_a_right_end_alone_can_fill_the_bar():
    async def steps(pilot: Pilot[Any]) -> None:
        await wait_for(pilot, lambda: line(pilot) == "? Keys q Quit")

    drive(Tool(right=RIGHT), steps, size=(13, 24))


@pytest.mark.parametrize("how", ["refresh", "focus"])
def test_the_bar_asks_again_when_textuals_footer_is_drawn_again(how: str):
    async def steps(pilot: Pilot[Any]) -> None:
        app = pilot.app
        assert isinstance(app, Tool)
        await until(pilot, AT[80])
        asked = app.asked
        app.shown = {"left": ["stop"]}
        if how == "refresh":
            app.refresh_bindings()
        else:
            app.set_focus(None)
        await until(pilot, "s Stop <>")
        assert app.asked > asked

    drive(Tool(), steps, size=(80, 24))


@pytest.mark.parametrize("width", [80, 140])
@pytest.mark.parametrize(
    ("named", "drawn"),
    [
        ({"left": ["move(1)"]}, "KJ Move <>"),
        ({"useful": ["move(1)", "move(-1)"]}, "KJ Move <>"),
        ({"right": ["scroll(-1)", "scroll(1)"]}, "<> ^d ^u Scroll"),
        ({"left": ["move(1)"], "useful": ["move(-1)", "stop"]}, "KJ Move|s Stop <>"),
        ({"left": ["stop", "stop"], "right": ["stop", "keys"]}, "s Stop <> ? Keys"),
        ({"useful": ["keys", "fold", "fold"], "right": ["keys"]}, "space Fold <> ? Keys"),
        ({"left": ["no", "stop"], "useful": ["move"], "right": ["scroll"]}, "s Stop <>"),
        ({}, "⏎ Open <>"),  # as `left` below: nothing named shows nothing
        (
            {"left": ["stop"], "only": [("x", "bell", "Ring"), ("escape,c", "back", "Back")]},
            "x Ring|esc Back <>",
        ),
        ({"only": Tool.BINDINGS[4:7]}, "KJ Move|space Fold <>"),
        ({"only": [Binding("j", "down", "Down", group=MOVE)]}, "j Down <>"),
    ],
)
def test_groups_repeats_unknown_names_and_only(named: dict[str, Any], drawn: str, width: int):
    async def steps(pilot: Pilot[Any]) -> None:
        await until(pilot, drawn, 3 if width >= 120 else 1)

    drive(Tool(**(named or {"left": ["open"]})), steps, size=(width, 24))


def test_only_leaves_again():
    async def steps(pilot: Pilot[Any]) -> None:
        app = pilot.app
        assert isinstance(app, Tool)
        usual = app.shown
        for shown, text in (
            ({**usual, "only": [("escape", "back", "Back")]}, "esc Back <>"),
            (usual, AT[80]),
        ):
            app.shown = shown
            app.refresh_bindings()
            await until(pilot, text)

    drive(Tool(), steps, size=(80, 24))


def test_a_click_does_what_the_key_does():
    async def steps(pilot: Pilot[Any]) -> None:
        app = pilot.app
        assert isinstance(app, Tool)
        app.set_focus(None)
        await until(pilot, AT[80])
        for display, action in (("⏎", "open"), ("K", "move(-1)"), ("J", "move(1)"), ("?", "keys")):
            for press in (True, False):
                app.ran.clear()
                (key,) = (key for key in keys(pilot) if key.key_display == display)
                if press:
                    await pilot.press(key.key)
                else:
                    await pilot.click(key, button=3)
                await wait_for(pilot, lambda action=action: app.ran == [action])

    drive(Tool(), steps, size=(80, 24))


def test_a_key_left_out_still_works():
    async def steps(pilot: Pilot[Any]) -> None:
        app = pilot.app
        assert isinstance(app, Tool)
        app.set_focus(None)
        await until(pilot, AT[80])
        assert "r" not in {key.key for key in keys(pilot)}
        await pilot.press("r")
        await wait_for(pilot, lambda: app.ran == ["reveal"])

    drive(Tool(), steps, size=(80, 24))


def test_a_keys_tooltip_is_its_bindings_or_its_description_and_never_markup():
    async def steps(pilot: Pilot[Any]) -> None:
        await until(pilot, AT[80])
        tips = {key.key: str(key.tooltip) for key in keys(pilot)}
        assert tips["enter"] == "Open the [project"
        assert tips["a"] == "Add agent"
        assert (tips["K"], tips["J"]) == ("Up", "Down")

    drive(Tool(), steps, size=(80, 24))


def test_textuals_footer_key_is_as_the_bar_uses_it():
    # It isn't public, so any release of Textual could change it.
    parameters = list(inspect.signature(FooterKey).parameters)
    assert parameters == [
        "key",
        "key_display",
        "description",
        "action",
        "disabled",
        "tooltip",
        "classes",
    ]
    key = FooterKey("a", "A", "Add", "add")
    assert (key.key, key.key_display, key.description, key.action) == ("a", "A", "Add", "add")
    assert key.compact


def test_it_takes_what_any_widget_takes():
    bar = KeysBar([], BarKeys, name="n", id="i", classes="a b")
    assert (bar.name, bar.id) == ("n", "i")
    assert bar.has_class("a", "b")


def test_the_keys_are_given_by_name():
    with pytest.raises(TypeError):
        BarKeys(["open"])  # ty: ignore[too-many-positional-arguments]
