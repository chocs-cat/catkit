# catkit-py

Instructions for coding agents. Codex reads this file; Claude Code reads it
through `CLAUDE.md`'s `@AGENTS.md` import.

catkit-py is the home for Python code that chocs-cat projects have in common:
today, the command-line tools tack and corral. It is published to PyPI as
`catkit-py` and imported as `catkit_py`; the name `catkit` on PyPI is an
unrelated project. The Go tools don't use it.

## Before you start

- Read `docs/decisions.md`. Those questions are settled: don't reopen one
  unless the user asks. When the user settles a new one, add an entry.

## Commands

- `uv sync`: set up a fresh checkout.
- `make check`: ruff, ty and the tests, as CI runs them. Run it once on the
  finished change, before the pull request is marked ready; earlier pushes need
  only the related tests and ruff.
- `uv run pytest tests/test_package.py`: one test file.

## Workflow

- One branch and pull request per change. Don't commit to `master` directly.
- Commit messages and pull request titles are Conventional Commits; see
  *Releases*.
- CI must pass before a merge; don't bypass a failing required check (no
  `gh pr merge --admin`).
- CI runs `make check` on Linux with Python 3.11, on the lowest supported
  Textual, and with 3.14, and installs the built package; change the matrix in
  `[repokit.ci]` in `.agents/repokit.toml`, and keep it small: a job needs a
  reason there.
- Keep README.md in step with any behavior change, in the same pull request. To
  write, check or update README.md, use repokit's readme skill
  (`repokit:readme`).

## Rules

- **No runtime dependencies.** Each one would become another resource in every
  tool's Homebrew formula.
- **Only `catkit_py.tui` uses Textual,** which the tools install themselves
  (DEC-7). Nothing else here imports that module, Textual or Rich.
- **Only code that at least two tools use.** What one tool needs stays in that
  tool.
- **Nothing here names a tool.** What differs between tools (command, package,
  formula, import name) is passed in by the caller.
- **The public API is a contract with released tools.** They cap the minor
  version (`>=0.1,<0.2`), so a breaking change is `feat!`, never a `fix`.
- **Tests never touch the real home directory, or run a real installer.** Use a
  temporary directory and a scratch `HOME`.

## Roadmap: GitHub Issues

The roadmap is the issue list on `chocs-cat/catkit-py`. Keep it current:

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

## Relay workflow

Work in this repository is built by fresh agent sessions that hand it to one
another through local process files and pull requests, using the relay
plugin's skills (`/relay:<skill>` in Claude Code, `$relay:<skill>` in Codex):

- `relay:go` runs whichever step comes next, as the status file's *Next*
  block records it. Start every fresh session with it.
- `relay:project` shapes an idea into settled design and an ordered delivery
  plan, makes design changes, and closes the project when its work is
  accepted.
- `relay:quick` makes a small change in one session: builds it, opens the pull
  request, and merges it once CI is green, or hands it to `relay:review` when
  it is risky (see *Risky changes*).
- `relay:plan` cuts the next chunk brief from the active project, or from an
  already-designed fix too big for one session.
- `relay:execute` builds the chunk in flight unit by unit on its own branch
  and draft pull request, then hands it back for review.
- `relay:review` reviews the chunk in flight, records the review, and either
  sends it back for rework or merges it.

Releases are not cut by the relay: the tool the *Releases* section names
cuts them. relay tells the release system from the repository: a
`release-please-config.json` at the root means release-please; otherwise a
*Releases* section means hand-cut releases from the changelog; otherwise
none. When something is releasable and no chunk is in flight, `relay:go`
offers a release and, on a yes, follows the *Releases* section.

When AGENTS.md has a *Roadmap: GitHub Issues* section, relay follows it, and
issues are on: ideas, bugs, and follow-ups are issues. Follow-ups are
collected at each hand-off and filed once the maintainer picks which, related
ones grouped into one. The design and delivery plan for anything bigger than
one chunk live in a project file, and each chunk in its brief, both linking
the issues they come from; a project, fix, or maintenance chunk may start from
an issue, and the pull request that finishes it closes it. Without that
section, follow-ups live in the status file.

When AGENTS.md has a *Workflow* section, its branch and pull request rules
apply to relay's work as written. Either way, a chunk, a `relay:quick` change,
and a planning change (doc fixes, decision-log entries) are each one change,
on its own branch (`chunk/<id>`, `quick/<slug>`, `plan/<slug>`) and pull
request into the integration branch.
Pull requests squash-merge, so the pull request title becomes the one commit
that reaches the integration branch, and it follows the repository's
commit-message rules (Conventional Commits, where the *Releases* section asks
for them). Unit commits on a chunk branch are exempt from those rules: they
keep relay titles (`P0002-C03-a: …`) and never reach the integration branch
on their own.

Code reaches the integration branch only through a chunk or quick pull
request, so every change gets tests and a CI run. The status file is the
handoff between sessions: run each step in a fresh session. Every step ends
with a few plain lines for the maintainer (what changed, what is worth
trying, what is next), and questions to the maintainer are about outcomes,
not internals.

The process files (status, chunk briefs, projects, and the two checklists)
live in `.relay/`, which git ignores: they are never committed, and there is
one copy whatever branch is checked out. A session in a linked worktree uses
the main working tree's `.relay/`. Never run `git clean -x` or `-X`: it
deletes them, and nothing else holds a copy. A chunk's remote record is its
pull request, whose body carries the executor's report and whose comments
carry the review. Tracked files (code, docs, the decision log, the changelog,
pull request titles) cite authority sections, decision IDs, issues, and pull
requests, never a chunk ID, a review finding, or a checklist entry.

Design docs hold contracts (what other code, stored data, and users rely on)
and the choices that had real trade-offs, not specs: wording, layout, and
internal structure are the executor's to decide and report in the pull
request, and the code and its tests are their record. Tests sit at the
boundaries (operations, output contracts, a few end-to-end flows), never
sleep for a fixed time, and keep the gate within its budget.

When code and an authority doc disagree, one of them is wrong: fix it and say
which. A decided entry in the decision log is not re-litigated. An entry is
only a choice with real alternatives that the maintainer ruled on; cite it at
the code site and in the doc that carries the rule.

### Settings

- **Integration branch:** `master`. Chunk and planning pull requests
  squash-merge here.
- **Release branch:** same as the integration branch.
- **Gate:** the command AGENTS.md's *Commands* section gives for running
  every check. It runs when this file says checks run. Where nothing here says,
  it passes once on the finished change, before the pull request is marked
  ready; each earlier unit commit needs the tests related to it and the
  linters; and a change to docs or instructions only needs neither, unless a
  check reads those files.
- **Gate budget:** 2 minutes. A change that pushes the gate past it makes its
  tests cheaper first.
- **Risky changes:** stored data, job handling, anything that could interrupt
  or lose work in progress, security, and release machinery, plus the public
  API (names, signatures and result fields that released tools rely on), and
  detecting an install and the commands that upgrade it. A `relay:quick` that
  touches one goes to `relay:review` instead of merging itself.
- **Authority:** `docs/design.md`, then `README.md`, then the public API's
  docstrings and types.
- **Status:** `.relay/status.md` (local)
- **Chunks:** `.relay/chunks/<ID>.md` (local)
- **Decision log:** `docs/decisions.md`, entries cited as `(DEC-n)`
- **Review checklist:** `.relay/review-checklist.md` (local)
- **Brief checklist:** `.relay/brief-checklist.md` (local)
- **Projects:** `.relay/projects/` (local; `index.md`, `template.md`, one
  `P####-slug.md` per project)
- **Tools:** `tools/`, review aids run by hand, outside the gate and the build
- **Review extras:** every rule in the *Rules* section holds, and README.md
  matches the change, in the same pull request.
- **Environment:** none beyond `uv` on `PATH`; `uv run` syncs the environment
  from `uv.lock`.
- **Repository settings:** relay needs squash merges and force-push blocked
  on `chunk/**` (a ruleset enforces it). Keep them when changing the
  repository's settings. Never force-push a chunk branch, whether or not
  GitHub enforces it.
