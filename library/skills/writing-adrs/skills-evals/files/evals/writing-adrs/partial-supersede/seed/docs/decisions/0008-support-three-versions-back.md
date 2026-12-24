# 0008. Support three versions back

- **Status:** Accepted
- **Date:** 2026-07-14

## Context

Stores on slow lines were up to seven versions behind, and each was a separate
fix.

## Decision

Support the current version and the three before it.

## Consequences

A store further behind must update before we help. Four builds a night instead
of eight.

## Alternatives considered

Supporting versions for a fixed time was rejected: release dates move.
