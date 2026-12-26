<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/chocs-cat/catkit-py/master/docs/logo-dark.svg">
  <img alt="catkit-py" src="https://raw.githubusercontent.com/chocs-cat/catkit-py/master/docs/logo-light.svg" height="64">
</picture>

catkit-py is the home for Python code that chocs-cat projects have in common.
Today those are the command-line tools
[tack](https://github.com/chocs-cat/tack) and
[corral](https://github.com/chocs-cat/corral). It is made for those projects
rather than for general use.

It is at an early stage: nothing is released yet.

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

[docs/design.md](https://github.com/chocs-cat/catkit-py/blob/master/docs/design.md)
has what each part promises.

## Development

Needs [uv](https://docs.astral.sh/uv/) and Python 3.11 or later:

```bash
uv sync
make check
```

`make check` runs ruff, ty and the tests, as CI does. The package on PyPI will be
`catkit-py`, imported as `catkit_py`; `catkit` there is an unrelated project.

## License

MIT; see [LICENSE](LICENSE).
