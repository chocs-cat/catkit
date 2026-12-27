"""The look the tools' full-screen interfaces share.

A tool bases its Textual app on `LookApp` and names its `Brand`:

    class MyApp(LookApp[None]):
        BRAND = Brand("mytool", glyph="▲", accent="#c678dd", accent_light="#7a2e91")

This is the only module here that uses Textual, which catkit-py doesn't install:
the tool requires it, within `>=8.2.8,<9` (DEC-7).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from functools import partial
from typing import Any, ClassVar, TypeVar

from rich.cells import cell_len
from rich.color import Color as RichColor
from rich.style import Style
from rich.table import Table
from rich.terminal_theme import TerminalTheme
from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding, BindingType
from textual.color import Color
from textual.command import CommandPalette
from textual.containers import Vertical, VerticalScroll
from textual.content import Content
from textual.events import Resize
from textual.geometry import Size
from textual.layouts.factory import LAYOUT_MAP  # not public: a test guards it
from textual.layouts.vertical import VerticalLayout
from textual.screen import ModalScreen
from textual.style import Style as TextualStyle
from textual.theme import BUILTIN_THEMES, Theme, ThemeProvider
from textual.widget import Widget
from textual.widgets import Footer, Header, Label, Static
from textual.widgets._footer import FooterKey  # not public: a test guards it

__all__ = [
    "GLYPHS",
    "STYLES",
    "BarKeys",
    "Brand",
    "FixedHeader",
    "KeyHints",
    "KeysBar",
    "KeysPanel",
    "LookApp",
    "status",
]

Result = TypeVar("Result")

GLYPHS: Mapping[str, str] = {"ok": "✓", "warn": "!", "error": "✗", "busy": "◐", "muted": "○"}
"""Each status's glyph, one column wide."""

# The terminal's own colours, because Textual draws those in the shades of the
# theme that is on: text already on the screen follows it (DEC-10). As styles,
# not names: Textual takes the string "green" for CSS's green.
STYLES: Mapping[str, Style] = {
    "ok": Style(color="green"),
    "warn": Style(color="yellow"),
    "error": Style(color="red"),
    "busy": Style(color="blue"),
    "muted": Style(color="bright_black"),
}
"""Each status's colour, for a whole Rich text or a part of one."""

# Their shades. Textual's $success, $warning and $error don't all read well as
# text, on the light theme above all.
_DARK = {
    "ok": "#4ebf71",
    "warn": "#e8c24a",
    "error": "#ee6a85",
    "busy": "#56a5e2",
    "muted": "#8f8f8f",
}
_LIGHT = {
    "ok": "#1c6b35",
    "warn": "#725a00",
    "error": "#a3223f",
    "busy": "#00538a",
    "muted": "#5c5c5c",
}

# How much of the text colour the header's and footer's background has (DEC-9).
_BAR_TINT = 0.04

# The columns from which a screen is `-wide`.
_WIDE = 120

_STYLESHEET = """
Header, .title-bar { background: $footer-background; }
.title-bar { height: 1; width: 1fr; padding: 0 1; text-style: bold; }
/* Textual's grows taller on a click, and has a button for the command palette. */
FixedHeader { height: 1; }
FixedHeader HeaderIcon, FixedHeader HeaderClockSpace { display: none; }

Footer { height: 3; padding: 1 0; }
.-medium Footer { padding: 1 2; }
.-wide Footer { padding: 1 3; }
.-short Footer { height: 1; padding: 0; }
.-short.-medium Footer { padding: 0 2; }
.-short.-wide Footer { padding: 0 3; }
/* Not the keys of a group, which Textual keeps together. */
.-wide Footer > FooterKey { margin-right: 2; }

KeysBar > .keys-gap { width: 1fr; min-width: 1; height: 1; }

/* The bar alone: its default colour is also the selected row's (DEC-9). */
Underline > .underline--bar { color: $accent; }

ModalScreen { align: center middle; }
ModalScreen ToastRack { dock: top; align: right top; margin-bottom: 0; }

.dialog {
    layout: look-dialog;
    width: 76; max-width: 100%; height: auto; max-height: 90%;
    border: thick $accent; background: $surface; padding: 1 2;
}
.dialog.wide { width: 90%; min-width: 76; }
/* As specific as the rule above, so that a tool's `.dialog.wide` wins over both. */
.-wide .dialog { max-width: 120; }
.dialog .title { width: 100%; height: auto; margin-bottom: 1; }
.dialog .body { height: auto; max-height: 100%; overflow-x: hidden; overflow-y: auto; }
/* Docked, they stay in view, and the body gets the height they leave. */
.dialog > .title { dock: top; }
.dialog > .foot { dock: bottom; }

KeyHints { max-width: 100%; }
KeyHints.dim { text-style: dim; }
.dialog > KeyHints { dock: bottom; width: 100%; margin-top: 1; }
/* The room its buttons leave, level with their text. In a row of the foot too. */
.foot KeyHints { width: 1fr; margin: 1 0 0 1; }

KeysPanel > .dialog { border-title-style: bold; }

.divided-left { border-left: solid $panel; padding: 0 1; }
.divided-top { border-top: solid $panel; padding: 0 1; }

.form .row { height: auto; margin-top: 1; }
.form .field { width: 18; height: auto; padding-top: 1; }
.form .row > Input, .form .row > TextArea { width: 1fr; }
.form .hint { width: 1fr; height: auto; margin-left: 18; color: $text-muted; }
.form .note { width: 1fr; height: auto; margin-bottom: 1; color: $text-muted; }
.form .section { width: 1fr; height: auto; margin-top: 1; text-style: bold; }
.form .foot { height: auto; padding: 0 1; border-top: solid $panel; }
.form .foot .hint { margin-left: 0; padding-top: 1; }
.form .foot Button { margin-left: 1; }
"""


class _DialogLayout(VerticalLayout):
    """Textual's vertical layout, for a box that can hold docked parts alone.

    Textual gives docked parts no room in a box as tall as its content, so a dialog
    with only a title and hints would be empty (design.md, *The stylesheet*).
    """

    name = "look-dialog"

    def get_content_height(
        self, widget: Widget, container: Size, viewport: Size, width: int
    ) -> int:
        parts = widget.displayed_children
        if not parts or not all(part.styles.is_docked for part in parts):
            return super().get_content_height(widget, container, viewport, width)
        # The rows each part takes at its edge, and its margin towards the other one.
        # Parts at the same edge are drawn over each other, so the largest counts.
        tops, bottoms = [(0, 0)], [(0, 0)]
        for placement in widget.arrange(Size(width, 0)).placements:
            styles, height = placement.widget.styles, placement.region.height
            if styles.dock == "top":
                tops.append((styles.margin.top + height, styles.margin.bottom))
            elif styles.dock == "bottom":
                bottoms.append((height + styles.margin.bottom, styles.margin.top))
        return max(
            top + max(below, above) + bottom for top, below in tops for bottom, above in bottoms
        )


# The names a stylesheet's `layout` can have.
LAYOUT_MAP[_DialogLayout.name] = _DialogLayout


@dataclass(frozen=True)
class Brand:
    """What makes a tool's interface its own."""

    name: str
    """Starts its themes' names: `<name>-dark` and `<name>-light`."""
    glyph: str
    """The character before its name in the header."""
    accent: str
    """Its colour on the dark theme, such as `#c678dd`."""
    accent_light: str
    """The same on the light theme, dark enough to read there."""


def status(word: str, text: str = "", glyph: str = "") -> Text:
    """The status's glyph, or `glyph`, and then `text`, in the status's colour."""
    mark = glyph or GLYPHS[word]
    return Text(f"{mark} {text}" if text else mark, style=STYLES[word])


def _theme(base: Theme, name: str, accent: str, shades: Mapping[str, str]) -> Theme:
    """One of Textual's themes with a brand's accent, quiet bars and the statuses."""
    colors = base.to_color_system().generate()
    bar = Color.parse(colors["background"]).blend(Color.parse(colors["foreground"]), _BAR_TINT)
    return replace(
        base,
        name=name,
        accent=accent,
        variables={
            **base.variables,
            "footer-background": bar.hex,
            # Textual's light theme has a colour of its own for these.
            "footer-key-foreground": accent,
            **{f"status-{word}": shade for word, shade in shades.items()},
        },
    )


def _terminal(base: TerminalTheme, shades: Mapping[str, str]) -> TerminalTheme:
    """`base` with the statuses' shades for the colours in `STYLES`."""
    colors: list[tuple[int, int, int]] = [base.ansi_colors[number] for number in range(16)]
    for word, shade in shades.items():
        color = STYLES[word].color
        assert color
        assert color.number is not None
        colors[color.number] = RichColor.parse(shade).get_truecolor()
    return TerminalTheme(base.background_color, base.foreground_color, colors[:8], colors[8:])


class FixedHeader(Header):
    """One line: the glyph of the app's brand in its accent, then the app's title.

    It is for a `LookApp`, whose stylesheet keeps it to that line.
    """

    def __init__(
        self, *, name: str | None = None, id: str | None = None, classes: str | None = None
    ) -> None:
        super().__init__(name=name, id=id, classes=classes)

    def format_title(self) -> Content:
        app = self.app
        assert isinstance(app, LookApp)
        return Content.assemble((f"{app.BRAND.glyph} ", "$accent"), super().format_title())


@dataclass(frozen=True, kw_only=True)
class BarKeys:
    """What a `KeysBar` shows now. An action is named as its binding has it."""

    left: Iterable[str] = ()
    """The actions always at the left end."""
    useful: Iterable[str] = ()
    """Those shown between the ends while they fit, most useful first."""
    right: Iterable[str] = ()
    """The actions always at the right end."""
    only: Iterable[BindingType] = ()
    """While there are any, these bindings are shown and nothing else."""


class _Entries:
    """The bar's entries for some bindings: one for each action, by its first
    key, or for all the actions of a `Binding.Group` together."""

    def __init__(self, bindings: Iterable[BindingType]) -> None:
        self._first: dict[str, Binding] = {}
        for binding in Binding.make_bindings(bindings):
            self._first.setdefault(binding.action, binding)
        self._groups: dict[Binding.Group, list[Binding]] = {}
        for binding in self._first.values():
            if binding.group:
                self._groups.setdefault(binding.group, []).append(binding)

    def named(
        self, actions: Iterable[str], but: Iterable[list[Binding]] = ()
    ) -> list[list[Binding]]:
        """The entries these actions are in, each once, without those in `but`."""
        found: list[list[Binding]] = []
        for action in actions:
            if binding := self._first.get(action):
                entry = self._groups[binding.group] if binding.group else [binding]
                if entry not in found and entry not in but:
                    found.append(entry)
        return found

    def all(self) -> list[list[Binding]]:
        return self.named(self._first)


class KeysBar(Footer):
    """A footer with the keys worth pressing now.

    `keys` is called each time the bar is drawn, which is when Textual's own footer
    is (a tool calls `refresh_bindings` when its answer changes) and when the bar's
    width changes. A key that is left out still works.
    """

    def __init__(
        self,
        bindings: Iterable[BindingType],
        keys: Callable[[], BarKeys],
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        super().__init__(
            name=name, id=id, classes=classes, compact=True, show_command_palette=False
        )
        self._look_entries = _Entries(bindings)
        self._look_keys = keys
        self._look_fitted = (0, 0)

    def compose(self) -> ComposeResult:
        if not self.size.width:
            return  # not laid out yet: the first resize draws it
        gap = 3 if self.app.size.width >= _WIDE else 1
        keys = self._look_keys()
        if only := _Entries(keys.only).all():
            yield from self._look_row(only, gap)
            return
        left = self._look_entries.named(keys.left)
        right = self._look_entries.named(keys.right, but=left)
        room = self.size.width - sum(self._look_width(entry) + gap for entry in left + right)
        for entry in self._look_entries.named(keys.useful, but=left + right):
            # No gap after the last one, which every entry so far has counted.
            if (width := self._look_width(entry)) <= room:
                left.append(entry)
                room -= width + gap
        yield from self._look_row(left, gap)
        if right:
            if left or room + gap > 0:  # it takes a column even where none is left
                yield Static(classes="keys-gap")
            yield from self._look_row(right, gap)

    def on_resize(self, event: Resize) -> None:
        # New keys can cause a resize too, of the same width.
        now = (event.size.width, self.app.size.width)
        if now != self._look_fitted:
            self._look_fitted = now
            self.refresh(recompose=True)

    def _look_row(self, entries: list[list[Binding]], gap: int) -> Iterable[FooterKey]:
        for number, entry in enumerate(entries, 1):
            *others, last = entry
            for binding in others:
                yield self._look_key(binding, "", self._look_inner_gap(entry))
            yield self._look_key(last, self._look_label(entry), gap if number < len(entries) else 0)

    def _look_key(self, binding: Binding, label: str, gap: int) -> FooterKey:
        key = FooterKey(binding.key, self.app.get_key_display(binding), label, binding.action)
        # Not FooterKey's own parameter, which would take it as markup.
        key.tooltip = Content(binding.tooltip or binding.description) or None
        # Here and not in the stylesheet, so that what is drawn is what was measured.
        key.styles.margin = (0, gap, 0, 0)
        return key

    def _look_width(self, entry: list[Binding]) -> int:
        label = self._look_label(entry)
        keys = sum(cell_len(self.app.get_key_display(binding)) for binding in entry)
        between = self._look_inner_gap(entry) * (len(entry) - 1)
        return keys + between + (cell_len(label) + 1 if label else 0)

    @staticmethod
    def _look_label(entry: list[Binding]) -> str:
        group = entry[0].group
        return group.description if group and len(entry) > 1 else entry[0].description

    @staticmethod
    def _look_inner_gap(entry: list[Binding]) -> int:
        group = entry[0].group
        return 0 if group and group.compact else 1


class KeyHints(Label):
    """The line of keys at the foot of a dialog.

    Each hint is its text, which is Textual markup, and the action of the screen
    that a click on it runs, or an empty string for none:

        KeyHints(("esc: cancel", "cancel"), ("↑/↓: scroll", ""), classes="dim")
    """

    ALLOW_SELECT = False

    def __init__(
        self,
        *hints: tuple[str, str],
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        super().__init__(self._line(hints), name=name, id=id, classes=classes)
        self.auto_links = False  # or Textual underlines what a click acts on

    def show(self, *hints: tuple[str, str]) -> None:
        """Replaces the hints. With none, the line stays, empty."""
        self.update(self._line(hints))

    @staticmethod
    def _line(hints: tuple[tuple[str, str], ...]) -> Content:
        parts = []
        for text, action in hints:
            part = Content.from_markup(text)
            if action:
                part = part.stylize(TextualStyle.from_meta({"@click": f"screen.{action}"}))
            parts.append(part)
        return Content("   ").join(parts)


class KeysPanel(ModalScreen[None]):
    """A dialog that lists every binding it is given.

    `groups` has the actions under each heading, and `extra` rows of two texts under
    each of its own, such as what the mouse does. Bindings in no group come last.
    """

    BINDINGS: ClassVar[list[BindingType]] = [Binding("escape,question_mark,q", "close", "Close")]

    def __init__(
        self,
        bindings: Iterable[BindingType],
        groups: Mapping[str, Iterable[str]],
        extra: Mapping[str, Iterable[tuple[str, str]]] | None = None,
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        super().__init__(name=name, id=id, classes=classes)
        self._look_bound: dict[str, list[Binding]] = {}
        for binding in Binding.make_bindings(bindings):
            self._look_bound.setdefault(binding.action, []).append(binding)
        self._look_groups = {heading: list(actions) for heading, actions in groups.items()}
        self._look_extra = {heading: list(rows) for heading, rows in (extra or {}).items()}

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog") as dialog:
            dialog.border_title = "Keys"
            with VerticalScroll(classes="body"):
                yield Static(self._look_listing())
            yield KeyHints(("↑/↓: scroll", ""), ("esc: close", "close"), classes="dim")

    def action_close(self) -> None:
        self.dismiss(None)

    def _look_listing(self) -> Table:
        grouped = {action for actions in self._look_groups.values() for action in actions}
        parts = [
            *((heading, self._look_rows(acts)) for heading, acts in self._look_groups.items()),
            *self._look_extra.items(),
            ("Other", self._look_rows(a for a in self._look_bound if a not in grouped)),
        ]
        table = Table.grid(padding=(0, 2))
        table.add_column(overflow="fold")
        table.add_column(overflow="fold")
        for heading, rows in parts:
            if not rows:
                continue
            if table.row_count:
                table.add_row()
            # A part's style, or the line would run on to the column's end.
            table.add_row(Text.assemble((heading, "bold underline")))
            for keys, does in rows:
                # Texts, because a table takes strings as markup.
                table.add_row(Text(keys, style="bold"), Text(does))
        return table

    def _look_rows(self, actions: Iterable[str]) -> list[tuple[str, str]]:
        """Each action's keys, and what they do."""
        rows = []
        for action in dict.fromkeys(actions):
            if bound := self._look_bound.get(action):
                keys = dict.fromkeys(self.app.get_key_display(binding) for binding in bound)
                texts = [*(b.tooltip for b in bound), *(b.description for b in bound)]
                rows.append((", ".join(keys), next(filter(None, texts), "")))
        return rows


class _Themes(ThemeProvider):
    """The palette's list of themes, where choosing one is a pick."""

    @property
    def commands(self) -> list[tuple[str, Callable[[], None]]]:
        app = self.app
        assert isinstance(app, LookApp)
        return [(name, partial(app._look_pick, name)) for name, _ in super().commands]


class LookApp(App[Result]):
    """Textual's `App` with the shared look. It takes what `App` takes.

    It offers its brand's dark and light theme and no others (DEC-8). It starts in the
    light one when `look_theme` is `light`, and in the dark one for anything else.
    """

    BRAND: ClassVar[Brand]

    # The screen gets the class of the last one it reaches, in each direction.
    HORIZONTAL_BREAKPOINTS = [(0, "-narrow"), (100, "-medium"), (_WIDE, "-wide")]  # noqa: RUF012
    VERTICAL_BREAKPOINTS = [(0, "-short"), (30, "-tall")]  # noqa: RUF012

    def __init__(self, *args: Any, look_theme: str | None = None, **kwargs: Any) -> None:
        brand = self.BRAND
        dark, light = (
            _theme(BUILTIN_THEMES[f"textual-{kind}"], f"{brand.name}-{kind}", accent, shades)
            for kind, accent, shades in (
                ("dark", brand.accent, _DARK),
                ("light", brand.accent_light, _LIGHT),
            )
        )
        first = light if look_theme == "light" else dark
        # Before App's own start, which would go by $TEXTUAL_THEME.
        self.set_reactive(App.theme, first.name)
        super().__init__(*args, **kwargs)
        for name in self.available_themes:
            self.unregister_theme(name)
        self.register_theme(dark)
        self.register_theme(light)
        # The classes a switch sets. App didn't have these themes yet, and took the
        # light one for a dark one.
        self.add_class(f"-theme-{first.name}", update=False)
        self.set_class(first.dark, "-dark-mode", update=False)
        self.set_class(not first.dark, "-light-mode", update=False)
        self.ansi_theme_dark = _terminal(self.ansi_theme_dark, _DARK)
        self.ansi_theme_light = _terminal(self.ansi_theme_light, _LIGHT)
        # App read them before it had these themes, and a tool's stylesheet is
        # parsed with them.
        self.stylesheet.set_variables(self.get_css_variables())
        # A source of its own, added before the tool's CSS_PATH and CSS are read:
        # of two rules as specific, the later one wins. As DEFAULT_CSS it would
        # lose to Textual's.
        self.stylesheet.add_source(_STYLESHEET, read_from=(__file__, "_STYLESHEET"))

    def look_theme_picked(self, theme: str) -> None:
        """Called when the user has picked a theme, with `dark` or `light` (DEC-12).

        A tool overrides it to save the word, and gives it back as `look_theme` at the
        next start. The start, and a theme the tool sets itself, aren't reported.
        """

    def search_themes(self) -> None:
        """Textual's list of themes, which reports the one that is picked."""
        self.push_screen(CommandPalette(providers=[_Themes], placeholder="Search for themes…"))

    def action_toggle_dark(self) -> None:
        """Switches between the brand's two themes, as a pick of the user's."""
        kind = "light" if self.current_theme.dark else "dark"
        self._look_pick(f"{self.BRAND.name}-{kind}")

    def _look_pick(self, name: str) -> None:
        self.theme = name
        self.look_theme_picked("dark" if self.current_theme.dark else "light")
