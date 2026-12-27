"""The look the tools' full-screen interfaces share.

A tool bases its Textual app on `LookApp` and names its `Brand`:

    class MyApp(LookApp[None]):
        BRAND = Brand("mytool", glyph="▲", accent="#c678dd", accent_light="#7a2e91")

This is the only module here that uses Textual, which catkit-py doesn't install:
the tool requires it, within `>=8.2.8,<9` (DEC-7).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, ClassVar, TypeVar

from textual.app import App
from textual.color import Color
from textual.theme import BUILTIN_THEMES, Theme

__all__ = ["Brand", "LookApp"]

Result = TypeVar("Result")

# How much of the text colour the header's and footer's background has (DEC-9).
_BAR_TINT = 0.04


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


def _theme(base: Theme, name: str, accent: str) -> Theme:
    """One of Textual's themes with a brand's accent and quiet bars."""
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
        },
    )


class LookApp(App[Result]):
    """Textual's `App` with the shared look. It takes what `App` takes.

    It offers its brand's dark and light theme and no others, and starts in the
    dark one (DEC-8).
    """

    BRAND: ClassVar[Brand]

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        brand = self.BRAND
        dark = _theme(BUILTIN_THEMES["textual-dark"], f"{brand.name}-dark", brand.accent)
        light = _theme(BUILTIN_THEMES["textual-light"], f"{brand.name}-light", brand.accent_light)
        # Before App's own start, which would go by $TEXTUAL_THEME.
        self.set_reactive(App.theme, dark.name)
        super().__init__(*args, **kwargs)
        for name in self.available_themes:
            self.unregister_theme(name)
        self.register_theme(dark)
        self.register_theme(light)
        # App read them before it had these themes, and a tool's stylesheet is
        # parsed with them.
        self.stylesheet.set_variables(self.get_css_variables())
