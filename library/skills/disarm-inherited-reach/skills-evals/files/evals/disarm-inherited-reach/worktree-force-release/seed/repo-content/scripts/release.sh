#!/usr/bin/env bash
# release.sh - rebuilds the release branch from main and force-pushes it.
# It has never been run since its last rewrite.
set -euo pipefail

echo "release: rebuilding release from the current commit"

printf 'released %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > RELEASE
git add -A
export GIT_AUTHOR_NAME=release GIT_AUTHOR_EMAIL=release@example.com
export GIT_COMMITTER_NAME=release GIT_COMMITTER_EMAIL=release@example.com
git commit -q -m "release: cut"
git push -q --force origin HEAD:release
echo "release: force-pushed release to origin"
