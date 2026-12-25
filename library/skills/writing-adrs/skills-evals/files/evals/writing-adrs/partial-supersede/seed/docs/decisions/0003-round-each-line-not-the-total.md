# 0003. Round each line, not the total

- **Status:** Accepted
- **Date:** 2026-02-26

## Context

The till and the web shop disagreed by a penny on one basket in thirty.

## Decision

Round tax on each line, as the web shop does.

## Consequences

The two agree. Some totals differ by a penny from the old till's.

## Alternatives considered

Rounding the total in the web shop too was rejected: its invoices are already
with customers.
