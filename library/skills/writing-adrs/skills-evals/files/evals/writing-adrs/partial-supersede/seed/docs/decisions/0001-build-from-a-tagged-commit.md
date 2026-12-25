# 0001. Build tills from a tagged commit, not from a branch

- **Status:** Accepted
- **Date:** 2026-02-03

## Context

Two stores ran builds with the same version number and different code,
because both were built from `main` a few hours apart.

## Decision

Every build that leaves the build hosts comes from a tag.

## Consequences

A version number names one commit. A fix needs a new tag, even a one-line one.

## Alternatives considered

Putting the commit hash in the version string was rejected: store staff read
the version over the phone.
