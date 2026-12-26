# Design

catkit-py is the home for Python code that chocs-cat projects have in common.
When two or more of them need the same thing, it is written and tested once
here, and each project uses it from the `catkit-py` package this repository
publishes. Code that only one project needs stays in that project.

Upgrading and release notices, below, are the first shared piece, not the
whole purpose. Other shared code gets its own section here as it is added.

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
