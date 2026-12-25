# 0007. Rebuild every supported version nightly

- **Status:** Accepted
- **Date:** 2026-06-09

## Context

A till that fails in the morning is reimaged from the last build, and twice
that build no longer installed because a base image had moved.

## Decision

Rebuild all supported versions every night on build-07 and publish them to the
reimaging server before the stores open at 6 AM.

## Consequences

A reimaged till gets a build proven to install that day. The night's run takes
about three hours, so a failure after 3 AM leaves the old builds in place.

## Alternatives considered

Pinning the base images was rejected: they carry the payment terminal's
security updates.
