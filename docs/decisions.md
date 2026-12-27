# Decisions

Settled questions, so they aren't reopened by accident. Each entry says what
was decided and why, and is cited from the docs and the code as `(DEC-n)`.

- An entry is a choice that had real alternatives and that the maintainer
  ruled on. Implementation details (wording, layout, internal structure) are
  not entries: the code and its tests record them.
- Add new entries at the end, numbered one past the greatest existing ID,
  with the month they were settled.
- To change one, discuss it first, then edit the entry in place (don't delete
  it) and add one line: "Changed YYYY-MM: … because …". Update every doc and
  code site that cites it. Never give a changed decision a new ID, and never
  append "clarified" paragraphs: if the wording was unclear, fix the wording.

Each entry has this shape:

```markdown
## DEC-1: <short title> (YYYY-MM)

What was decided and why, in a paragraph or two: the alternatives it rules
out and the reason they lost.

*Where:* the docs that carry the rule, if any.
```

## DEC-1: A tool upgrades only the install that is running (2026-12)

An install can be upgraded only when the running files belong to the
environment the installer would change. Going by that environment alone was
turned down: with `PYTHONPATH`, or a virtual environment that sees the system's
packages, it would upgrade one copy and leave the running one as it is.
Added 2026-12-26.

*Where:* design.md, *Finding the install*.

## DEC-2: The installed version counts, not the running one (2026-12)

When something newer than the running copy is out, `plan` asks the installed
copy its version and goes by that. The install may have been upgraded since
the tool started. Comparing with the running version alone was turned down: it
is one process cheaper, but runs an installer for nothing and then reports a
failure. Added 2026-12-26.

*Where:* design.md, *Upgrading*.

## DEC-3: Commands to run by hand use `sh -c` only for fish (2026-12)

A command shown to run by hand is a subshell, `(cd / && …)`, and
`sh -c 'cd / && …'` when `$SHELL` is fish, which has no subshells. Showing
`sh -c` to everyone was turned down: it is harder to read. Added 2026-12-26.

*Where:* design.md, *Upgrading*.

## DEC-4: Ctrl-C is the installer's to act on (2026-12)

While an installer runs, the tool doesn't end on Ctrl-C: it waits for the
installer, starts nothing further, and reports what is installed. Python's own
handling was turned down: it kills an installer that takes more than a moment
to stop, which can leave a half-made install. Added 2026-12-26.

*Where:* design.md, *Upgrading*.

## DEC-5: `run` sends output somewhere, and never collects it (2026-12)

`run` takes a file or a descriptor for the installer's output. An option to
collect it and add its end to the error was turned down: only one tool needs
that, and it can pass a temporary file. Added 2026-12-26.

*Where:* design.md, *Upgrading*.

## DEC-6: The daily look gets its facts from the caller (2026-12)

The process that looks is catkit-py's own, and is handed the tool, the install
and the state folder. Having it import the tool and find them out again was
turned down: each tool would need an entry point for it, and its own way to
pass on a relative state folder. Added 2026-12-26.

*Where:* design.md, *Noticing releases*.

## DEC-7: catkit-py uses Textual without requiring it (2026-12)

Only `catkit_py.tui` imports Textual, and catkit-py doesn't declare it: the tools
that use the module already install it. Requiring it was turned down: every tool's
Homebrew formula would list it, those without screens too. The price is that no
installer checks a tool's Textual version against the one catkit-py needs, so the
range is documented and tested instead. Added 2026-12-27.

*Where:* design.md, *Textual*; AGENTS.md, *Rules*.

## DEC-8: Each tool has two themes and no others (2026-12)

An app offers its own dark and light theme, and Textual's are taken off the list.
Leaving Textual's in was turned down: the look, the status colours above all, is
only checked on these two. Added 2026-12-27.

*Where:* design.md, *Themes*.

## DEC-9: The accent marks, and the bars stay quiet (2026-12)

The accent colours the header's glyph, the footer's keys, dialog borders and the
underline of tabs. The selected row stays blue in every tool. The header and footer
have the theme's background with 4% of its text colour mixed in. The exact
background was turned down after comparing screenshots: a footer under a pane of
almost the same colour runs into it. Added 2026-12-27.

*Where:* design.md, *Themes*.

## DEC-10: Five status words, and a tool picks its own glyph (2026-12)

The statuses are ok, warn, error, busy and muted. A tool with more states maps
several to one word and tells them apart by glyph, never by a colour of its own. A
sixth word was turned down: it needs one more colour that reads well on both themes
and looks like none of the others or the accents. Added 2026-12-27.

*Where:* design.md, *Statuses*.

## DEC-11: Any mouse button presses a key or a button (2026-12)

The shared look leaves clicks as Textual has them. Taking only the left button was
turned down, though terminals use the others to paste or to open a menu, and such a
click can press something: it means replacing Textual's internal classes, which can
break every tool at once when Textual changes. Added 2026-12-27.

*Where:* design.md, *Keys*.

## DEC-12: A picked theme is saved as `dark` or `light` (2026-12)

Tools save one of these two words in their own config. The theme's full name was
turned down: it is harder to type by hand, and the names could then never change.
Added 2026-12-27.

*Where:* design.md, *Remembering the theme*.
