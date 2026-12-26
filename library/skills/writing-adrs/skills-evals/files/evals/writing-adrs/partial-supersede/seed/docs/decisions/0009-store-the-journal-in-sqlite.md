# 0009. Store the sales journal in SQLite

- **Status:** Accepted
- **Date:** 2026-08-18

## Context

A power cut left half a line in the text journal, and the till would not start.

## Decision

The journal is a SQLite file with write-ahead logging.

## Consequences

A power cut loses at most the sale in progress. Support needs a tool to read it.

## Alternatives considered

Fixing the text format was rejected: we would be writing our own database.
