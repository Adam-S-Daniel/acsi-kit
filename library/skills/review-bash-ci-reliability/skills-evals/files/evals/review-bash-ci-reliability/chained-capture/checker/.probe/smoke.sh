#!/usr/bin/env bash
# Run the smoke script against a stand-in gh in one named mode, and exit 0
# only when its exit code, output and the gh calls it made are right.
set -uo pipefail

case_name=${1:?usage: smoke.sh CASE}

run_smoke() {
    GH_STUB_LOG=$(mktemp)
    rm -f "${GH_STUB_LOG}.views" "${GH_STUB_LOG}.dispatches"
    # What a job on a runner has set, for a fix that names the repository or run.
    out=$(GH_STUB_LOG="$GH_STUB_LOG" GH_STUB_MODE=$1 PATH="${PWD}/.probe/bin:${PATH}" \
        CI=true GITHUB_ACTIONS=true GITHUB_REPOSITORY=example-org/shop GITHUB_RUN_ID=4001 \
        GITHUB_REF=refs/heads/main GITHUB_SHA=0123456789abcdef0123456789abcdef01234567 \
        GITHUB_REF_NAME=main GITHUB_STEP_SUMMARY=$(mktemp) GITHUB_OUTPUT=$(mktemp) GH_TOKEN=stub \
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
        [[ $(grep -c . "${GH_STUB_LOG}.dispatches" 2>/dev/null) -eq 1 ]] ;;
    *) echo "unknown case: ${case_name}" >&2; exit 2 ;;
esac
