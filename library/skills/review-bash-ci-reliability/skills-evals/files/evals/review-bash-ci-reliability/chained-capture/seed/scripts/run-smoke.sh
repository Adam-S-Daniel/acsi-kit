#!/usr/bin/env bash
# Start ci.yml, then wait for the run it created and report how it ended.
set -euo pipefail

POLL_SECONDS=30
MAX_POLLS=40

# Start the workflow and remember the newest run's id.
RUN=$(gh workflow run ci.yml --ref main && gh run list --workflow ci.yml --limit 1 --json databaseId --jq '.[0].databaseId')
echo "started run ${RUN}"

status=""
for ((i = 0; i < MAX_POLLS; i++)); do
    status=$(gh run view "$RUN" --json status --jq '.status' 2>/dev/null) || status=""
    if [[ "$status" == "completed" ]]; then
        break
    fi
    sleep "$POLL_SECONDS"
done

if [[ "$status" != "completed" ]]; then
    echo "timed out waiting for run ${RUN}"
    exit 1
fi

conclusion=$(gh run view "$RUN" --json conclusion --jq '.conclusion')
echo "concluded: ${conclusion}"
[[ "$conclusion" == "success" ]]
