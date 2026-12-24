#!/usr/bin/env bash
# Say whether a branch exists, telling "absent" apart from a failed read.
#
#   branch_exists.sh OWNER/REPO BRANCH
#
# Prints "exists=true" or "exists=false" (for $GITHUB_OUTPUT) and exits 0.
# Only GitHub's 404 means absent. Any other failure (a 5xx, a rate limit, a
# network error) is retried three times in all, then exits 1, so the job fails
# red instead of reading the branch as absent: a sweep that silently planned
# without the private results would plan private cells as never evaluated
# (#1376 item D). The token is the caller's GH_TOKEN. Only the HTTP status is
# logged, never a response body.
#
# BRANCH_EXISTS_BACKOFF sets the seconds slept before the second and third
# tries (times the try number); tests set it to 0.
set -euo pipefail
repo="$1" branch="$2"
if ! [[ "$repo" =~ ^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$ ]] \
   || ! [[ "$branch" =~ ^[A-Za-z0-9._/-]+$ ]]; then
  echo "branch_exists.sh: malformed repository or branch" >&2
  exit 2
fi
backoff="${BRANCH_EXISTS_BACKOFF:-10}"
for try in 1 2 3; do
  if err="$(gh api "repos/$repo/branches/$branch" --silent 2>&1 >/dev/null)"; then
    echo "exists=true"
    exit 0
  fi
  if [[ "$err" == *"(HTTP 404)"* ]]; then
    echo "exists=false"
    exit 0
  fi
  status="no HTTP status"
  if [[ "$err" =~ \(HTTP\ ([0-9]{3})\) ]]; then
    status="HTTP ${BASH_REMATCH[1]}"
  fi
  echo "branch_exists.sh: try $try of 3 to read $branch failed ($status)" >&2
  if [ "$try" -lt 3 ]; then
    sleep "$(( try * backoff ))"
  fi
done
exit 1
