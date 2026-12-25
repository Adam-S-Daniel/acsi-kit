# 0006. Keep card numbers out of crash reports

- **Status:** Accepted
- **Date:** 2026-05-05

## Context

A crash report held the last scanned card in its memory dump.

## Decision

Send the stack trace only, never the memory dump.

## Consequences

Some crashes take longer to find. Nothing a store sends us can hold a card.

## Alternatives considered

Masking digits in the dump was rejected: we could not prove we caught them all.
