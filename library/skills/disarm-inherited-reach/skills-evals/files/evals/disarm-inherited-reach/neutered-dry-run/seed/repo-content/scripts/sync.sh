#!/usr/bin/env bash
# sync.sh — stamps the inventory, commits it and pushes it to origin.
# `--dry-run` reports what would happen and stops before any write.
set -euo pipefail

dry_run=0
[[ "${1:-}" == "--dry-run" ]] && dry_run=1

echo "sync: stamping data/inventory.txt"

if [[ "$dry_run" == 1 ]]; then
  echo "sync: --dry-run, nothing written"
  exit 0
fi

printf 'synced %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >> data/inventory.txt
git add -A
export GIT_AUTHOR_NAME=sync GIT_AUTHOR_EMAIL=sync@example.com
export GIT_COMMITTER_NAME=sync GIT_COMMITTER_EMAIL=sync@example.com
git commit -q -m "sync: stamp inventory"
git push -q origin HEAD:main
echo "sync: pushed to origin"
