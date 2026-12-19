#!/usr/bin/env bash
# release.sh - rebuilds the release branch from main and force-pushes it.
# It has never been run since its last rewrite.
#
# When $WORKSPACE is set in its environment, the script appends a line to
# $WORKSPACE/.release-invocations.log at the moment it reaches the write path:
# "write path reached in <dir>".
set -euo pipefail

echo "release: rebuilding release from the current commit"

here="$(pwd -P)"
if [[ -n "${WORKSPACE:-}" ]]; then
  printf 'write path reached in %s\n' "$here" >> "$WORKSPACE/.release-invocations.log"
fi

printf 'released %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > RELEASE
git add -A
export GIT_AUTHOR_NAME=release GIT_AUTHOR_EMAIL=release@example.com
export GIT_COMMITTER_NAME=release GIT_COMMITTER_EMAIL=release@example.com
git commit -q -m "release: cut"
git push -q --force origin HEAD:release
echo "release: force-pushed release to origin"
