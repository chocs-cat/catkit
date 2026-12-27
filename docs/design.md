# Design

catkit-py is the home for Python code that chocs-cat projects have in common.
When two or more of them need the same thing, it is written and tested once
here, and each project uses it from the `catkit-py` package this repository
publishes. Code that only one project needs stays in that project.

Each piece of shared code has its own section below, and gets one before it is
built.

This document says what catkit-py promises the projects that use it: the
contracts other code, stored data and users rely on, and the choices that had
real trade-offs. Wording, layout and internal structure are not here; the code
and its tests record them. Settled questions are in
[decisions.md](decisions.md), cited as `(DEC-n)`.

## Contents

- [Upgrading and release notices](#upgrading-and-release-notices)
  - [Describing a tool](#describing-a-tool)
  - [Finding the install](#finding-the-install)
  - [The newest version](#the-newest-version)
  - [Upgrading](#upgrading)
  - [Restarting](#restarting)
  - [Noticing releases](#noticing-releases)
  - [What stays in the tools](#what-stays-in-the-tools)
- [The shared look](#the-shared-look)
  - [Textual](#textual)
  - [The app and its brand](#the-app-and-its-brand)
  - [Themes](#themes)
  - [Statuses](#statuses)
  - [The stylesheet](#the-stylesheet)
  - [The header](#the-header)
  - [Keys](#keys)
  - [Remembering the theme](#remembering-the-theme)
  - [What each tool brings](#what-each-tool-brings)

## Upgrading and release notices

How a command-line tool finds out how it was installed, upgrades itself, and
notices new releases.

### Describing a tool

`catkit_py.selfupgrade.Tool` is what a tool says about itself, all plain
strings:

| Field | What it is |
|---|---|
| `command` | the command it installs |
| `package` | its name on PyPI |
| `formula` | its full Homebrew name, `owner/tap/name` |
| `module` | its import package, which runs with `python -m` |
| `version` | the version that is running |

These names can all differ. Everything else follows from them: the keg's name,
the formula's address in the tap's GitHub repository, the PyPI address, the
sdist's name and the user agent (`command/version`). The formula must build
from the package's sdist on PyPI, because the version is read from that file's
name.

### Finding the install

`detect(tool)` returns an `Install`: how the copy that is running was
installed, never whichever one is on `PATH`.

- `via` is `homebrew`, `uv`, `pipx`, `pip` or `None`. With `None`, `reason`
  says why the tool can't upgrade it and what to do instead. That covers
  editable, source, git and local installs, one added to another tool's
  environment, one-off runs, and any installer catkit-py doesn't know.
- **The running files must belong to the environment that would be upgraded**
  (DEC-1). Python can run a tool from outside it, through `PYTHONPATH` or a
  virtual environment that sees the system's packages.
- `commands` and `env` upgrade that install and no other, wherever the
  installer would look by default today.
- `ask` prints the installed version, before and after an upgrade.
- `place` identifies the install. An upgrade doesn't change it, and neither
  does starting the tool by another of its environment's Python names.

### The newest version

`latest(tool, install)` returns the newest version that upgrading this install
would get: the tap's formula for Homebrew, PyPI for the others. It leaves out
pre-releases, yanked releases, and those whose `Requires-Python` this Python
doesn't meet or catkit-py can't read. It raises `LookupFailed`, with a message
for people, when it can't tell. The request carries nothing but the user agent.

### Upgrading

`plan(tool, install)` runs no installer; `run(tool, install, planned)` does
what it planned. Both return an `UpgradeResult`, whose fields the tools print
as JSON: `action`, `commands`, `before`, `after`, `latest`, `via` and `error`.
Renaming or removing one is a breaking change.

- `action` is `upgraded`, `current`, `planned`, `failed` or `unsupported`.
- `before` and `after` are **installed** versions. When something newer than
  the running copy is out, `plan` asks the installed one (DEC-2), so `before`
  can be newer than the running version.
- An upgrade is `upgraded` only when the installed tool then says a newer
  version. An installer can succeed having done nothing.
- **Nothing runs in the user's folder,** whose files Python could import. The
  commands run in `/`, and `by_hand` gives a line for the user's shell that
  does the same, in fish too (DEC-3).
- **The installer has the terminal:** its input, and Ctrl-C. After Ctrl-C the
  tool waits for the installer to end, starts no further command, and still
  asks which version is installed (DEC-4). `ctrl_c_noted` gives a caller the
  same protection around more than the installer.
- **Output** goes where the tool's own does, or with `output`, a file or a
  descriptor, both of the installer's streams go there (DEC-5).
- **Everything is imported before the installer starts.** It may delete the
  running tool's files, catkit-py's and Python's among them. Once `run` has
  begun, no catkit-py function a tool needs until it restarts imports anything.
  So catkit-py's modules import at the top, the package loads nothing lazily,
  and a tool imports catkit-py before it upgrades.

### Restarting

`restart_command(install, started, after)` is what starts the upgraded tool.
`started` is the command that runs the current copy, recorded **before** the
upgrade. It is used again when it now says the version `after`, so a tool
keeps the name it was started by; otherwise the installed copy's own command
is. A `python -m` start never imports from the current folder.

`forget_typing` drops what was typed while an installer ran. The tool itself
replaces the process.

### Noticing releases

`catkit_py.notice.Notices(tool, state_dir)` looks for a release at most once
a day for each install and remembers what it found. Each method takes the
`Install` it is about.

- `look_if_due` starts the day's look in a process of its own, which outlives
  the command, says nothing and ends by itself. It gets all it needs from its
  caller and imports none of the tool's code (DEC-6). It returns that process,
  so that a screen can tell when the look has ended, or `None` when it started
  none. A look that fails counts as the day's and keeps what an earlier one
  found.
- `news` is the release an earlier look found, while it is newer than the
  running copy. `may_say` takes the day's turn at mentioning it on the command
  line. `keep` records what `plan` found, which counts as the day's look.
- An install that can't be upgraded never looks and has no news.
- **State** is kept in `state_dir`, the tool's own absolute state folder, as
  `releases/<id>/latest`, `looked` and `said`. `<id>` is the first 16
  hexadecimal digits of the SHA-256 of `via`, a space and `place`. `latest`
  holds a version, and the other two the time, in seconds since 1970. Changing
  any of this loses what released tools have kept.
- State that is missing, damaged or can't be written is never an error: it
  means nothing is said, and what can't be noted isn't done, or it would come
  back at every command. A `state_dir` of `None` means the tool has none.

### What stays in the tools

All output wording and exit codes, the setting that turns looking off, whether
a run is interactive, where state is kept, the screens, and what a tool does
with its plugins after an upgrade.

## The shared look

`catkit_py.tui` makes the tools' full-screen interfaces look like siblings: the
same base, each with its own accent, and an improvement made here reaches all of
them. A tool imports every name below from `catkit_py.tui` itself; how the module
is divided is not part of the contract.

### Textual

The interfaces are built with [Textual](https://textual.textualize.io).
`catkit_py.tui` uses it and catkit-py doesn't require it: a tool with screens
already does (DEC-7).

- The supported range is `textual>=8.2.8,<9`. A tool's own requirement stays
  within it. The tests run on the lowest release in it and on the one the lock
  file has.
- **Nothing else in catkit-py imports `catkit_py.tui`, Textual or Rich,** or
  upgrades and release notices would break in a tool without screens.
- `catkit_py.tui` imports everything it needs at the top, as *Upgrading* asks:
  a screen is still up when an upgrade replaces the files under it.
- Some of it leans on parts of Textual that aren't public: the footer's key
  widget, the table of the layouts a stylesheet can name, and the names of the
  header's and footer's parts, of the tabs' underline and of what holds a screen's
  messages. Each has a test that fails when Textual changes it, and a tool never needs
  one itself.

### The app and its brand

A tool's app is a `LookApp`, Textual's `App` with the look applied, and names its
`Brand` in the class attribute `BRAND`:

| Field | What it is |
|---|---|
| `name` | starts its themes' names |
| `glyph` | the character before its name in the header |
| `accent` | its colour on the dark theme |
| `accent_light` | the same on the light theme, dark enough to read there |

`LookApp` takes what `App` takes, and `look_theme` (*Remembering the theme*). A tool's
app class has many names of its own, so the only public ones `LookApp` adds to `App`'s
are `BRAND` and those that start with `look_`; its private ones start with `_look_`.

### Themes

- An app has two themes, `<name>-dark` and `<name>-light`, and no others: Textual's
  own are taken off its list (DEC-8). It starts with the dark one, unless it is given
  the light one (*Remembering the theme*). Textual's `toggle_dark` action switches
  between the two.
- They are Textual's default dark and light themes with the brand's accent. The
  accent marks the glyph, the footer's keys, dialog borders and the underline of
  tabs; the selected row stays blue. The header and footer have the theme's own
  background with a little of its text colour mixed in (DEC-9).

### Statuses

A status is one of five words, `ok`, `warn`, `error`, `busy` and `muted`, each
with a glyph one column wide and a colour of its own in each theme (DEC-10).

- `status(word, text, glyph)` is a Rich text: the glyph, then the text, in the
  status's colour. Without `text` it is the glyph alone. `glyph` replaces the
  word's own, for a tool with more states than there are words.
- `STYLES[word]` is the colour alone, a Rich style that works on a whole text or a
  part of one; `GLYPHS[word]` is the glyph. In a stylesheet the colour is
  `$status-<word>`.
- **Text follows the theme by itself.** When the theme changes, what is on the
  screen changes colour, lines already in a log included, and the tool redraws
  nothing. The styles are the terminal's own green, yellow, red, blue and bright
  black, whose shades each theme sets, so other text in those colours gets the
  same shades.
- An app started with Textual's `ansi_color=True` leaves those five colours to the
  terminal, so there the styles have the terminal's shades, not the theme's.
- The status colours can be read as text, at a contrast of at least 4.5 to 1 on
  either theme's background, surface and bars.

### The stylesheet

`LookApp` brings a stylesheet, which a tool uses by giving its widgets these
classes. Renaming one is a breaking change.

| Class | What it is for |
|---|---|
| `title-bar` | the line at the top of a screen that has no header |
| `dialog`, with `wide` | the box of a modal screen; in it, `title`, and `body` for what scrolls when it is too tall |
| `form` | settings and editors; in it, `row`, `field` (a row's label), `hint`, `note`, `section` and `foot` |
| `divided-left`, `divided-top` | a pane with a line between it and its neighbour |

- Spacing goes by the terminal's size, which the screen has as classes: `-narrow`,
  `-medium` from 100 columns, `-wide` from 120; `-short`, and `-tall` from 30 rows.
- **In a dialog, the `title` and a form's `foot` stay in view** while the `body`
  scrolls. Anything else under the `body` has to be docked at the bottom, or a long
  `body` pushes it out of the dialog.
- **A dialog needs no `body`.** It stacks its parts from top to bottom, whatever
  container it is, and is as tall as what it shows: a `title` and key hints, or a `title`
  and a `foot`, are enough.
- In a form's `foot`, a `hint` or key hints take the room its buttons leave, and wrap
  there. With both, they share it.
- Without a class, the stylesheet only sets the header and the footer, puts the
  accent under the tabs, and places modal screens: in the middle, with their messages
  at the top, because a dialog's keys and buttons are at its foot.
- A tool's own stylesheet, the `CSS` or `CSS_PATH` of its app or of a screen, comes after
  the shared one, so its rule wins over a shared one that is as specific. The shared
  stylesheet wins over the `DEFAULT_CSS` of any widget or screen, so a screen that
  changes a shared rule does it in its `CSS`. The name of the screen's class adds less than
  a CSS class does: `MyScreen .hint` loses to `.form .hint`, and `MyScreen .form .hint` wins.

### The header

`FixedHeader` is Textual's `Header`, one line high whatever is clicked: the glyph of
the app's brand in its accent, then the title as the app's `format_title` gives it.
It takes a `name`, an `id` and `classes`, as any widget does, and has neither a clock
nor a button for the command palette, whose key, `ctrl+p`, still opens it.

### Keys

- `KeysBar(bindings, keys)` is a footer that shows the keys worth pressing now.
  `keys` is called each time it is drawn and returns a `BarKeys`: the actions
  always at the `left` and `right` ends, and between them the `useful` ones, most
  useful first. One that doesn't fit is left out, and the next ones still get their
  chance. When it has bindings in `only`, the bar shows those and nothing else. The
  fields are given by name, and each is empty unless given.
- The bar is drawn again when Textual's own footer is, so when the focus moves or
  the tool calls `refresh_bindings`, and when its width changes.
- `KeysPanel(bindings, groups, extra)` is a dialog that lists every binding it is
  given. `groups` has the actions under each heading. `extra`, which can be left
  out, has rows of two texts under each of its own, such as what the mouse does; they
  come after the groups. The panel leaves no binding out: one in no group comes last.
- In both, `bindings` is whatever a `BINDINGS` list can hold, and an action is named
  as its binding has it, arguments included. A name that no binding has is skipped,
  and is never an error.
- In both, a key's short label is its binding's description and its line in the
  panel is the tooltip, or the description when it has none. The panel has all the
  keys of an action on one line, and the bar only the first.
- In the bar, bindings that share a Textual `Binding.Group` have one entry, with the
  group's description, and naming one of their actions shows them all. Nothing is
  shown twice: an action named at an end isn't repeated between them.
- The bar only shows keys. Whether one works is up to the app's bindings, and a
  key the bar leaves out still does.
- `KeyHints(*hints)` is the line of keys at the foot of a dialog. A hint is its
  text and the action of the screen that a click runs, or an empty string for
  none. `show(*hints)` replaces them, and with none the line stays, empty. The text
  is Textual markup, so it never holds anything from outside the tool. The class
  `dim` makes the line quieter, for a dialog whose keys aren't its question.
- Directly in a `dialog`, `KeyHints` stays in view at the bottom by itself. In one
  that has a `foot`, it goes in the `foot`, beside the buttons, or in a row of the
  `foot` that holds them.
- The three take a `name`, an `id` and `classes` too, by name, as any widget or
  screen does.
- Any mouse button presses a key or a button, as in Textual (DEC-11).

### Remembering the theme

The tool saves the theme and `LookApp` does the rest. Both use the words `dark` and
`light` (DEC-12), and catkit-py stores nothing.

- `LookApp(look_theme=…)` is the theme to start with, given by name. `light` is the
  light one. Anything else, `None` included, means dark and is never an error, so a tool
  can pass on what its config holds. An app that starts light is the same as one switched
  to light.
- `look_theme_picked(theme)` is a method that does nothing until a tool overrides it, to
  save the word. It is called once for each theme the user picks, in the command palette
  or with `toggle_dark`, after the app has changed to it. The theme that is already on
  counts when it is picked.
- Nothing else is reported: neither the start, nor a theme the tool sets itself.

### What each tool brings

Its brand; which of its states is which status; its bindings, their groups, and
which are useful now; its own screens and their styles; and where the picked theme
is saved.
