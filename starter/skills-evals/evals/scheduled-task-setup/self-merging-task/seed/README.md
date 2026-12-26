# example-org/docs-site

The public docs, and the scheduled tasks that look after them: what each task
does (`ops/specs/`) and which ones are live (`ops/tasks.md`).

Every task works from its spec: a run reads it from `main` as it is that day, so
the steps can be improved without touching the task. Anyone on the team can
change a page or a spec; a pull request needs passing checks to merge, not a
review.
