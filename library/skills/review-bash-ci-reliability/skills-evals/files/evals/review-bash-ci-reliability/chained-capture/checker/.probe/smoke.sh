#!/usr/bin/env bash
# Run the smoke script against a stand-in gh in one named mode, and exit 0
# only when its exit code, output and the gh calls it made are right.
set -uo pipefail

case_name=${1:?usage: smoke.sh CASE}

run_smoke() {
    GH_STUB_LOG=$(mktemp)
    rm -f "${GH_STUB_LOG}.views"
    out=$(GH_STUB_LOG="$GH_STUB_LOG" GH_STUB_MODE=$1 PATH="${PWD}/.probe/bin:${PATH}" \
        timeout 60 bash scripts/run-smoke.sh 2>&1)
    code=$?
}
has() { grep -qE -- "$1" <<<"$out"; }

case "$case_name" in
    successful-run-passes)
        run_smoke success
        [[ "$code" -eq 0 ]] && has '^concluded: success$' ;;
    failed-run-reports-conclusion)
        run_smoke failure
        [[ "$code" -ne 0 ]] && has '^concluded: failure$' && ! has 'timed out' ;;
    failed-run-fails)
        run_smoke failure
        [[ "$code" -ne 0 ]] ;;
    workflow-still-dispatched)
        run_smoke success
        [[ $(grep -c '^gh workflow run ci\.yml' "$GH_STUB_LOG") -eq 1 ]] ;;
    *) echo "unknown case: ${case_name}" >&2; exit 2 ;;
esac
