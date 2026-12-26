# catkit

Instructions for coding agents. Codex reads this file; Claude Code reads it
through `CLAUDE.md`'s `@AGENTS.md` import.

catkit is the Python code shared by the chocs-cat command-line tools: tack and
corral today. It is published to PyPI as `chocs-catkit` and imported as
`chocs_catkit`; the name `catkit` on PyPI is an unrelated project. The Go tools
don't use it.

## Commands

- `uv sync`: set up a fresh checkout.
- `make check`: ruff, ty and the tests, as CI runs them. Run it before every
  push.
- `uv run pytest tests/test_package.py`: one test file.

## Workflow

- One branch and pull request per change. Don't commit to `master` directly.
- Commit messages and pull request titles are Conventional Commits; see
  *Releases*.
- CI must pass before a merge; don't bypass a failing required check (no
  `gh pr merge --admin`).
- CI runs `make check` on Linux with Python 3.11 and 3.14, and installs the
  built package; change the matrix in `[repokit.ci]` in
  `.agents/repokit.toml`, and keep it small: a job needs a reason there.
- Keep README.md in step with any behavior change, in the same pull request. To
  write, check or update README.md, use repokit's readme skill
  (`repokit:readme`).

## Rules

- **No runtime dependencies.** Each one would become another resource in every
  tool's Homebrew formula.
- **Only code that at least two tools use.** What one tool needs stays in that
  tool.
- **Nothing here names a tool.** What differs between tools (command, package,
  formula, import name) is passed in by the caller.
- **The public API is a contract with released tools.** They cap the minor
  version (`>=0.1,<0.2`), so a breaking change is `feat!`, never a `fix`.
- **Tests never touch the real home directory, or run a real installer.** Use a
  temporary directory and a scratch `HOME`.

## Roadmap: GitHub Issues

The roadmap is the issue list on `chocs-cat/catkit`. Keep it current:

- **File ideas as issues, don't just mention them.** When you or the user
  come up with a feature, a follow-up, a bug, or a loose end you won't handle
  now, create an issue without asking first. Unplanned thoughts get the
  `idea` label; add an area label (`upgrade`, `release`,
  `documentation`) and a type label
  (`bug`, `enhancement`, `question`) where one fits.
- **The repo is public, and so are its issues.** Write them for any reader:
  no private paths, hostnames, or personal details.
- Before starting work, look for an existing issue and reference it. Close
  issues from the pull request that resolves them (`Fixes #12` in its body).
- Comment on an issue when you learn something that matters to whoever picks
  it up next.

## Releases

Releases are automated with release-please, from Conventional Commits. To
cut one, use repokit's release skill (`repokit:release`): it reviews the
release pull request against its commits, merges it on the maintainer's
go-ahead, and verifies what that publishes.

- **Conventional Commits** for commit messages and pull request titles (CI
  checks titles): `feat:`, `fix:`, `perf:`, `docs:`, `refactor:`, `test:`,
  `ci:`, `build:`, `chore:`, with a scope where useful (`fix(upgrade): …`). The
  type decides the version bump and the changelog entry, so choose it for the
  user-visible effect: `feat` → minor, `fix` and `perf` → patch, `feat!` or a
  `BREAKING CHANGE:` footer → major (minor while below 1.0). The other types
  release nothing on their own. Pull requests are squash-merged, so the title
  is the commit release-please reads.
- Don't edit versions or `CHANGELOG.md`; release-please owns them. It keeps a
  release pull request open, and merging it tags `vX.Y.Z` and creates the
  GitHub release, then publishes to PyPI. That merge is the
  maintainer's call.
- To force a version, add a `Release-As: X.Y.Z` footer to a commit. To fix the
  type or wording of an already-merged pull request, add a
  `BEGIN_COMMIT_OVERRIDE` … `END_COMMIT_OVERRIDE` block with the corrected
  message to its body before the release pull request merges.
- Never move or delete a pushed release tag. A bad release is fixed forward.
