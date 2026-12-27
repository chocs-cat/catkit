<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/chocs-cat/catkit-py/master/docs/logo-dark.svg">
  <img alt="catkit-py" src="https://raw.githubusercontent.com/chocs-cat/catkit-py/master/docs/logo-light.svg" height="64">
</picture>

catkit-py is the home for Python code that chocs-cat projects have in common.
Today those are the command-line tools
[tack](https://github.com/chocs-cat/tack) and
[corral](https://github.com/chocs-cat/corral). It is made for those projects
rather than for general use.

It is at an early stage: before 1.0, a new minor version can break the tools that
use it.

## Install

Add it to a project's dependencies, capped below the next minor version:

```bash
uv add 'catkit-py>=0.1,<0.2'
```

It needs Python 3.11 or later, on macOS or Linux, and has no dependencies of its own.
It is imported as `catkit_py`; `catkit` on PyPI is an unrelated project.

One module, `catkit_py.tui`, uses [Textual](https://textual.textualize.io), which
catkit-py doesn't install. A tool that imports it requires Textual itself, within
`textual>=8.2.8,<9`.

## Usage

`catkit_py.selfupgrade` lets a command-line tool upgrade itself. It finds out how
the running copy was installed (Homebrew, uv, pipx or pip), looks up the newest
version, upgrades that install and no other, and says what starts the new copy.
Any other install, such as an editable one, gets a reason instead.

```python
import sys

from catkit_py import selfupgrade

tool = selfupgrade.Tool(
    command="mytool",
    package="mytool-cli",  # on PyPI
    formula="owner/tap/mytool",  # on Homebrew
    module="mytool",
    version="1.2.0",  # the one that is running
)

install = selfupgrade.detect(tool)
result = selfupgrade.plan(tool, install)  # runs no installer
if result.action == "planned":
    result = selfupgrade.run(tool, install, result)
if result.action == "upgraded":
    print(f"upgraded {result.before} -> {result.after}")
elif result.error:
    sys.exit(result.error)
```

`catkit_py.notice` tells a tool about its own newer releases. At most once a day for
each install, it looks for one in a process of its own, so nobody waits for it, and
keeps what it finds in the tool's state folder for the next command:

```python
from pathlib import Path

from catkit_py import notice

notices = notice.Notices(tool, Path.home() / ".local/state/mytool")
notices.look_if_due(install)  # returns at once
news = notices.news(install)  # what an earlier look found
if news and notices.may_say(install):  # once a day
    print(f"mytool {news} is out", file=sys.stderr)
```

After `plan`, `notices.keep(install, result.latest)` records what it found, which
counts as the day's look.

`catkit_py.tui` makes the tools' full-screen interfaces look alike. An app based on
`LookApp`, which is Textual's `App` with the shared look, has a dark and a light theme
in its own accent. It starts in the dark one unless it is told otherwise:

```python
from textual.app import ComposeResult
from textual.widgets import Static

from catkit_py.tui import BarKeys, Brand, FixedHeader, KeysBar, KeysPanel, LookApp, status


class MyApp(LookApp[None]):
    BRAND = Brand("mytool", glyph="▲", accent="#c678dd", accent_light="#7a2e91")
    TITLE = "mytool"
    BINDINGS = [
        ("r", "retry", "Retry"),
        ("question_mark", "keys", "Keys"),
        ("q", "quit", "Quit"),
    ]
    failed = 1

    def compose(self) -> ComposeResult:
        yield FixedHeader()
        yield Static(status("ok", "3 synced"))
        yield Static(status("error", "1 failed"), id="failed")
        yield KeysBar(self.BINDINGS, self.bar_keys)

    def bar_keys(self) -> BarKeys:
        useful = ["retry"] if self.failed else []
        return BarKeys(useful=useful, right=["keys", "quit"])

    def action_retry(self) -> None:
        self.failed = 0
        self.query_one("#failed", Static).update(status("ok", "1 retried"))
        self.refresh_bindings()  # draws the bar again

    def action_keys(self) -> None:
        self.push_screen(KeysPanel(self.BINDINGS, {"Sync": ["retry"], "App": ["keys", "quit"]}))


MyApp().run()
```

`FixedHeader` is one line with the brand's glyph in the accent, then the app's title.
It stays one line when clicked, and `ctrl+p` still opens the command palette.

`status` gives a text in the colour of one of five words, `ok`, `warn`, `error`,
`busy` and `muted`, after a glyph. The colours read well on both themes, and text on
the screen follows a change of theme by itself. `STYLES` has each colour as a Rich
style and `GLYPHS` each glyph; in a stylesheet the colours are `$status-ok` and so on.

The user picks a theme in the command palette, or with a key that the tool binds to
Textual's `toggle_dark` action. The app then calls `look_theme_picked` with `dark` or
`light`, which the tool saves where it likes and gives back as `look_theme` at the next
start. With `None`, or any word but `light`, the app starts dark:

```python
from pathlib import Path

saved = Path.home() / ".config/mytool/theme"


class MyRememberingApp(MyApp):
    def look_theme_picked(self, theme: str) -> None:
        saved.parent.mkdir(parents=True, exist_ok=True)
        saved.write_text(theme)


theme = saved.read_text() if saved.exists() else None
MyRememberingApp(look_theme=theme).run()
```

`KeysBar` is a footer with only the keys worth pressing now. It asks the tool each time
it is drawn: the actions in `left` and `right` are always there, and those in `useful`,
most useful first, while they fit. While `only` has bindings, it shows just those.
`KeysPanel` is a dialog with every key, under the headings it is given; a binding in none
of them comes last.

`KeyHints` is the line of keys at the foot of a dialog. Each hint is a text and the
screen's action that a click on it runs, or an empty string for none:

```python
KeyHints(("[b]y[/b] close", "answer(True)"), ("[b]n[/b] cancel", "answer(False)"))
```

The app also brings a stylesheet, which a tool uses by giving its widgets classes:
`dialog` for the box of a modal screen, with a `title` and, if it needs one, a `body` that scrolls;
`form` for settings and editors; and `title-bar`, `divided-left` and `divided-top`. A
rule as specific in the tool's own `CSS` wins.
[*The stylesheet*](https://github.com/chocs-cat/catkit-py/blob/master/docs/design.md#the-stylesheet)
in docs/design.md lists every class.

[docs/design.md](https://github.com/chocs-cat/catkit-py/blob/master/docs/design.md)
has what each part promises.

## Development

Needs [uv](https://docs.astral.sh/uv/) and Python 3.11 or later:

```bash
uv sync
make check
```

`make check` runs ruff, ty and the tests, as CI does.

## License

MIT; see [LICENSE](https://github.com/chocs-cat/catkit-py/blob/master/LICENSE).
