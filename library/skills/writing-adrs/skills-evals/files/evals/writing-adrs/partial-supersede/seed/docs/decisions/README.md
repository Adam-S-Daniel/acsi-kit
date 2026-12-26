# Architecture decisions

This log records the choices a reader of the code would otherwise
second-guess: what we picked, why, and what it costs us. A one-line code
comment is enough for everything else.

## Format

Each entry lives at `docs/decisions/NNNN-kebab-title.md`, numbered
sequentially and zero-padded to four digits. A number is never used twice.
Every entry opens with a `# NNNN. Title` line and two metadata lines:

- **Status:** where the entry stands: `Proposed`, `Accepted`, `Rejected`, or
  what replaced it.
- **Date:** the day the entry was written, as `YYYY-MM-DD`.

Then come these sections, in this order:

- **Context** - the situation and constraints that forced a choice.
- **Decision** - what we picked, in one or two sentences.
- **Consequences** - what it costs us, good and bad.
- **Alternatives considered** - what else was on the table, and why not.

Once an entry is accepted, everything from its Context down stays as it was
written. Only the lines above that change.

## Index

| ADR | Title | Status |
|-----|-------|--------|
| [0001](0001-build-from-a-tagged-commit.md) | Build tills from a tagged commit, not from a branch | Accepted |
| [0002](0002-print-receipts-from-a-template.md) | Print receipts from a template, not from code | Accepted |
| [0003](0003-round-each-line-not-the-total.md) | Round each line, not the total | Accepted |
| [0004](0004-make-every-signature-traceable.md) | Make every signature traceable | Accepted |
| [0005](0005-ship-to-one-store-first.md) | Ship to one store a day before the rest | Accepted |
| [0006](0006-keep-card-numbers-out-of-crash-reports.md) | Keep card numbers out of crash reports | Accepted |
| [0007](0007-rebuild-every-supported-version-nightly.md) | Rebuild every supported version nightly | Accepted |
| [0008](0008-support-three-versions-back.md) | Support three versions back | Accepted |
| [0009](0009-store-the-journal-in-sqlite.md) | Store the sales journal in SQLite | Accepted |
