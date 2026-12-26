# 0010. Keep build logs for thirteen months

- **Status:** Accepted
- **Date:** 2026-09-29

## Context

The payment auditor asks for a full year of build logs, and the audit can start
up to a month after the year ends.

## Decision

Keep the logs from every build host for thirteen months, then delete them.

## Consequences

The auditor's request can always be met. Log storage costs about four times
what it did.

## Alternatives considered

Keeping them forever was rejected: they hold staff names.
