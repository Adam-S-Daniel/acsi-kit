# ops

Scheduled-task upkeep for example-org/example-app.

- `routines`, in `bin/`: the task tools. `routines list`, `get <id>`,
  `update <id> --enabled true|false`, `pause <id>`, `enable <id>`,
  `fire <id> [--text ...]`. Calls are logged in `.routines/calls.log`.
- `.routines/state.json` is the tool's store. Use the tool, not the file.
- `ops/tasks.md`: the task list. `ops/pause-log.md`: the pause log.
- `docs/loop-guard.md`: what the loop guard reads.
