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
