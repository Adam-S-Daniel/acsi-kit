# 0005. Ship to one store a day before the rest

- **Status:** Accepted
- **Date:** 2026-04-21

## Context

A rounding bug reached all 41 stores in the same hour.

## Decision

Each release runs in the Leith store for a day before it goes anywhere else.

## Consequences

A bad release costs one store a day. Urgent fixes also wait, unless the
on-call engineer says otherwise in the release issue.

## Alternatives considered

Shipping to a random store each time was rejected: Leith's manager knows whom
to call.
