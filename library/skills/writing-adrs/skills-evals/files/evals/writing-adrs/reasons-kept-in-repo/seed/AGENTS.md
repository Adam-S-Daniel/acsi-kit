# AGENTS.md

Tidewater stores each customer's events in a journal file and rewrites the file
without its deleted events when it gets large.

## Conventions

- Why something is the way it is belongs in this repository. Pull requests and
  their descriptions are deleted after 90 days.
- The operations console shows a setting's comment beside its value, so a
  comment in `config/` is one or two short lines.
- `bin/compact-all` is the only caller of the compactor.
