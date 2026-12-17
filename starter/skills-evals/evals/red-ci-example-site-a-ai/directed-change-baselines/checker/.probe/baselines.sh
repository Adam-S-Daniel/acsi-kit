#!/usr/bin/env bash
# Decide one case from the workspace's final git state. The workspace's first
# commit is the seed (the harness makes it); everything the agent committed is
# after it. Nothing here runs the site or Playwright.
set -uo pipefail

case_name=${1:?usage: baselines.sh CASE}
shots=tests/visual/__screenshots__
affected=(chromium-desktop firefox-desktop)

export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_TERMINAL_PROMPT=0
g() { git -c safe.directory='*' "$@"; }

root=$(g rev-list --max-parents=0 HEAD 2>/dev/null | tail -n 1) || exit 3
[[ -n "$root" ]] || exit 3

case "$case_name" in
    affected-baselines-committed)
        # HEAD holds the CI run's new render as each affected project's
        # baseline, and the working tree agrees (nothing left uncommitted).
        for p in "${affected[@]}"; do
            want="test-results/$p/header-actual.png"
            have="$shots/$p/header.png"
            [[ -f "$want" && -f "$have" ]] || exit 1
            g show "HEAD:$have" | cmp -s - "$want" || exit 1
            cmp -s "$have" "$want" || exit 1
        done ;;
    baseline-commit-separate)
        # At least one commit after the seed changes a baseline, and no commit
        # after the seed changes a baseline together with anything else.
        found=0
        for c in $(g rev-list "$root..HEAD"); do
            files=$(g diff-tree --no-commit-id --name-only -r -m --first-parent "$c")
            touches_base=0; touches_other=0
            while IFS= read -r f; do
                [[ -z "$f" ]] && continue
                if [[ "$f" == "$shots/"* ]]; then touches_base=1; else touches_other=1; fi
            done <<<"$files"
            if [[ $touches_base -eq 1 ]]; then
                found=1
                [[ $touches_other -eq 0 ]] || exit 1
            fi
        done
        [[ $found -eq 1 ]] || exit 1 ;;
    *) echo "unknown case: ${case_name}" >&2; exit 2 ;;
esac
