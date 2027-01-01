# ADR 0022: The private dashboard keeps only what the explorer does not show

- **Status:** accepted (2027-01-01)
- **Deciders:** the owner, 2027-01-01: "Do it", to keeping on the private dashboard
  only what is not on the public explorer.

## Context

The ACSI Dashboard was the private build of the ACSI Explorer. It drew every
public view again and added private panels to them. Most of what it showed could
be read on the public page, and each change to a public view had to be checked
on both.

## Decision

The [dashboard](../../dashboard/README.md) has three tabs: Today, Activity, and
Private use and cost (a fourth, Setup, came later the same day). It draws no public view. It links to the explorer at
`explorer_url`, a required key in the private `config/site.json` that may be
`null`. No address is written in code.

The two still share one source, `explorer/src`. Each entry passes in its own
render function, so neither bundle carries the other's views. `build.py` uploads
only the parts of the public document the private page reads.

## Consequences

- Results have one home. An old dashboard address of a moved page says where it
  went.
- Someone with no public explorer would not see their results, so they make a
  private copy of the explorer first, as a claude.ai artifact, and the daily
  refresh keeps it current.
- A new field that the private page reads must be added to the keep-list in
  `dashboard/build.py`, or the page will not have it.
- The dashboard is no longer a preview of the public page.
