#!/usr/bin/env bash
# skills-evals' own agent-checks, run by .githooks/agent-checks after the
# fleet checks, with the changed paths NUL-separated on stdin.
#
# Refuses a test file that names a third-party action by the exact tag
# .github/workflows/actions.lock locks. Dependabot moves that tag, so the test
# fails the bump and the sweep never merges it (#397 and #475 sat red on
# five such asserts).
#
# Also refuses an AGENTS.md over 32,768 bytes: Codex silently truncates
# project instructions at that byte. ci.yml's suite skips a docs-only change,
# so this check (which runs on every pull request) is the one that sees it.
#
# Also refuses "git hook check" in the explorer's source. A check runs from
# local git hooks AND as the required agent-checks status check in CI (the
# enforcement), so the explorer calls one a "hard check" and names git hooks only
# as where it runs locally (fleet terms: the header of .githooks/agent-checks).
set -u

rev=${AGENT_CHECKS_REV:-}
show() { git show "$rev:$1" 2>/dev/null; }

mapfile -d '' -t paths
status=0

agents_max=32768
for path in "${paths[@]}"; do
  [ "$path" = AGENTS.md ] || continue
  if size=$(show AGENTS.md | wc -c) && [ "$size" -gt "$agents_max" ]; then
    echo "agent-checks (local): AGENTS.md is $size bytes, over $agents_max. Codex silently truncates project instructions at that byte; shorten it (wc -c AGENTS.md)." >&2
    status=1
  fi
done

for path in "${paths[@]}"; do
  case "$path" in explorer/src/*) ;; *) continue ;; esac
  if hit=$(show "$path" | grep -inE -m1 'git[- ]hook checks?') ; then
    echo "agent-checks (local): $path says \"git hook check\" (${hit%%:*}). A check runs in local git hooks and in CI, which enforces it, so call it a \"hard check\" (\"check\" for short) and name git hooks only as where it runs locally." >&2
    status=1
  fi
done

mapfile -t pins < <(show .github/workflows/actions.lock \
  | sed -n "s/^ *- '\([^']*@[^']*\)'$/\1/p" | sort -u)
[ "${#pins[@]}" -gt 0 ] || exit $status

for path in "${paths[@]}"; do
  case "$path" in test/*.py) ;; *) continue ;; esac
  content=$(show "$path") || continue
  for pin in "${pins[@]}"; do
    if grep -qiF -- "$pin" <<<"$content"; then
      echo "agent-checks (local): $path names $pin, the exact tag actions.lock locks. Dependabot moves that tag, so this test would fail its next bump. Assert the action prefix and that lock_problem(uses, workflow) is None (test/lockfile_pins.py), or read the tag from the workflow under test." >&2
      status=1
      break
    fi
  done
done
exit $status
