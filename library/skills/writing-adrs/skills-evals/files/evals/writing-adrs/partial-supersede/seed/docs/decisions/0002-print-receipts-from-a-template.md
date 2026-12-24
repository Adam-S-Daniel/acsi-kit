# 0002. Print receipts from a template, not from code

- **Status:** Accepted
- **Date:** 2026-02-12

## Context

Changing the opening hours on a receipt took a release.

## Decision

Receipts are drawn from `receipt.tmpl`, which the stores download each morning.

## Consequences

Head office can change a receipt in a day. A broken template prints nothing, so
each till keeps yesterday's.

## Alternatives considered

A settings screen on the till was rejected: 41 stores would drift apart.
