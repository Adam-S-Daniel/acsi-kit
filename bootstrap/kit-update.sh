#!/usr/bin/env bash
# kit-update.sh [--config fleet.env] [--dry-run] --ref <kit tag or commit> --kit-repo <owner/repo> [--recorded <ref>]
#
# The body of bootstrap/templates/kit-update.yml, the scheduled workflow an
# adopter adds to their _agent-guidance repo (docs/kit-updates.md). It runs
# from a checkout of the kit at --ref, with a token from the adopter's own
# guidance-sync App, and:
#
#   1. does nothing, and closes the open kit-update issue, when --ref equals
#      --recorded (the ref .github/kit-version holds on _agent-guidance's
#      default branch: the kit version the adopter last took up);
#   2. for each fleet repo that exists (kit_tree names its starter folder),
#      runs this folder's copy-starter.sh --update: one pull request on
#      kit-update/<folder> that replaces the files the repo never changed,
#      merges the kit's changes into the ones it did, and leaves alone and
#      lists the ones that need a person. Optional content a repo holds
#      (add-content.sh) is put into a scratch copy of the kit first, so an
#      update never takes it away. A repo whose history holds no setup commit
#      to compare with gets --missing-only instead: one pull request on
#      starter/<folder> with only the files it lacks, and each file that
#      differs is listed to merge by hand, except the ones the fleet owns or
#      regenerates (owned_path), which always differ and are only counted;
#   3. opens or refreshes one pull request on kit-update/record that writes
#      --ref to .github/kit-version in _agent-guidance. Merging it is the
#      adopter's "I have taken this version up": the next run is then a no-op;
#   4. opens or refreshes ONE issue in _agent-guidance, labeled kit-update and
#      marked with a comment, that lists each repo's outcome and the steps no
#      workflow can do (the adopter's kit clone, fleet.env, Apps, secrets,
#      claude.ai routines).
#
# fleet.env is written by the workflow from repository variables
# (docs/kit-updates.md). Every write is idempotent: a branch, pull request or
# issue that exists is reused, so a rerun adds nothing. --dry-run reports and
# writes nothing. Commits are made as OWNER_NAME and the owner's GitHub
# noreply address, because an App token has no user of its own to read.
# Needs: git, gh, jq, python3, and for skills-evals node and npm
# (copy-starter.sh).

set -euo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=lib/common.sh
. "$HERE/lib/common.sh"
# shellcheck source=lib/pr.sh
. "$HERE/lib/pr.sh"

REF="" RECORDED="" KIT_REPO=""
HOST=_agent-guidance
RECORD_FILE=.github/kit-version
RECORD_BRANCH=kit-update/record
LABEL=kit-update
MARKER='<!-- kit-update-issue -->'
parse_common_args "$@"
set -- "${REST_ARGS[@]}"
while [ $# -gt 0 ]; do
  case $1 in
    --ref) [ $# -ge 2 ] || die "--ref needs a tag or commit"; REF=$2; shift ;;
    --recorded) [ $# -ge 2 ] || die "--recorded needs a ref (or an empty string)"; RECORDED=$2; shift ;;
    --kit-repo) [ $# -ge 2 ] || die "--kit-repo needs owner/repo"; KIT_REPO=$2; shift ;;
    *) die "unknown option: $1" ;;
  esac
  shift
done
require_tools git jq python3 "$GH"
load_config "$CONFIG"
ref_ok() { [[ $1 =~ ^[A-Za-z0-9][A-Za-z0-9._/-]{0,98}$ && $1 != *..* ]]; }
ref_ok "$REF" || die "--ref must be a tag or commit (letters, digits, . _ / -)"
if [ -n "$RECORDED" ]; then ref_ok "$RECORDED" || die "--recorded is not a tag or commit"; fi
[ -n "$KIT_REPO" ] || die "--kit-repo is required: the kit's owner/name, for the links in the issue"
[[ $KIT_REPO =~ ^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$ ]] || die "--kit-repo must be owner/name"
HOST_FULL=$CFG_OWNER/$HOST

# ---- the open kit-update issue, if any (set by find_issue)
ISSUE=""
find_issue() {
  gh_read "repos/$HOST_FULL/issues?state=open&labels=$LABEL&per_page=100" || { [ "$GH_HTTP" = 404 ] || die "could not list issues of $HOST_FULL (HTTP $GH_HTTP)"; GH_OUT='[]'; }
  ISSUE=$(jq -r --arg m "$MARKER" '[.[] | select(.pull_request == null) | select((.body // "") | contains($m))][0].number // empty' <<<"$GH_OUT")
}

if [ "$REF" = "$RECORDED" ]; then
  log "the kit is at $REF, the version already recorded: nothing to do"
  find_issue
  if [ -n "$ISSUE" ]; then
    gh_write_api POST "repos/$HOST_FULL/issues/$ISSUE/comments" "$(jq -n --arg b "Kit $REF is recorded as taken up, so this issue is closed. The next newer kit reopens the list in a new issue." '{body: $b}')"
    gh_write_api PATCH "repos/$HOST_FULL/issues/$ISSUE" '{"state":"closed","state_reason":"completed"}'
    did "closed issue #$ISSUE"
  fi
  finish; exit 0
fi

# An App token has no user: commit as the owner's noreply address (lib/pr.sh).
if [ -z "${KIT_GIT_EMAIL:-}" ]; then
  gh_read_or_die "users/$CFG_OWNER" "your GitHub account $CFG_OWNER"
  uid=$(jq -r '.id // empty' <<<"$GH_OUT")
  [[ $uid =~ ^[1-9][0-9]{0,11}$ ]] || die "$CFG_OWNER has no numeric id"
  export KIT_GIT_NAME=$CFG_OWNER_NAME KIT_GIT_EMAIL="$uid+$CFG_OWNER@users.noreply.github.com"
fi

# ---- 2. each repo's starter pull request
# Files the fleet owns or regenerates, each at one exact path: skills.lock,
# .github/workflows/actions.lock, and at the repo root package-lock.json,
# README.md, AGENTS.md, repos.yml and fleet.yml. Each repo's copy differs from
# the starter by design, so listing them would bury the real differences. A
# lockfile deeper in the tree (a test fixture, an eval seed, a hook's
# package-lock.json) is the kit's own and is listed like any other file.
owned_path() {
  case $1 in
    skills.lock | .github/workflows/actions.lock | package-lock.json) return 0 ;;
    README.md | AGENTS.md | repos.yml | fleet.yml) return 0 ;;
  esac
  return 1
}
LINES=()
# run_copy <mode>: copy-starter.sh for $repo from $SRC_KIT; sets rc and url.
run_copy() {
  local args=(--config "$CONFIG" "$1")
  [ "$DRY_RUN" = 0 ] || args+=(--dry-run)
  rc=0
  bash "$SRC_KIT/bootstrap/copy-starter.sh" "${args[@]}" "$SRC_KIT/starter/$tree" "$CFG_OWNER/$repo" >"$BOOT_WORK/copy.out" 2>"$BOOT_WORK/copy.err" || rc=$?
  url=$(grep -oE 'https://[^[:space:]]+/pull/[0-9]+' "$BOOT_WORK/copy.out" | tail -n 1 || true)
}
# Which repos exist, and the optional content they hold.
EXISTING=() HELD=()
for repo in "${FLEET_REPOS[@]}"; do
  tree=$(kit_tree "$repo") || continue
  if ! gh_read "repos/$CFG_OWNER/$repo"; then
    [ "$GH_HTTP" = 404 ] || die "could not read $CFG_OWNER/$repo (HTTP $GH_HTTP)"
    LINES+=("- \`$repo\`: not created yet, so nothing to update")
    continue
  fi
  EXISTING+=("$repo")
  clone_repo "$CFG_OWNER/$repo" "$BOOT_WORK/held/$repo" --depth 1
  ids=$(python3 -I -B "$HERE/lib/content.py" present --kit "$KIT" --tree "$tree" --repo "$BOOT_WORK/held/$repo") \
    || die "could not read which optional content $repo holds (see above)"
  while IFS= read -r p; do [ -z "$p" ] || HELD+=("$p"); done <<<"$ids"
done
SRC_KIT=$KIT
if [ ${#HELD[@]} -gt 0 ]; then
  ids=$(printf '%s\n' "${HELD[@]}" | LC_ALL=C sort -u | paste -sd, -)
  SRC_KIT=$BOOT_WORK/kit
  mkdir -p "$SRC_KIT"
  cp -a "$KIT/bootstrap" "$KIT/starter" "$KIT/library" "$SRC_KIT/"
  python3 -I -B "$SRC_KIT/bootstrap/lib/content.py" install --kit "$SRC_KIT" --items "$ids" --record "$BOOT_WORK/content-choices.json" > "$BOOT_WORK/content.out" \
    || die "could not put the optional content your repos hold ($ids) into the kit's copy (see above)"
  log "put the optional content your repos hold into the kit's copy: $ids"
fi
for repo in "${EXISTING[@]}"; do
  tree=$(kit_tree "$repo")
  run_copy --update
  if [ "$rc" = 0 ]; then
    line="- \`$repo\`: "
    if [ -n "$url" ]; then line+="update pull request: $url"; else line+="nothing to update"; fi
    listed=$(sed -n 's/^LISTED: //p' "$BOOT_WORK/copy.err")
    if [ -n "$listed" ]; then
      line+=". $(wc -l <<<"$listed" | tr -d ' ') file(s) need you and were left alone:"$'\n'"$(head -n 50 <<<"$listed" | sed 's/`/'"'"'/g; s/^\(.*\): \([^:]*\)$/  - `\1`: \2/')"
    fi
    LINES+=("$line"); continue
  fi
  # 3: no setup commit in the repo's history to compare with.
  [ "$rc" != 3 ] || run_copy --missing-only
  if [ "$rc" != 0 ]; then
    LINES+=("- \`$repo\`: the updater stopped: $(grep -m1 '^ERROR: ' "$BOOT_WORK/copy.err" | sed 's/^ERROR: //' || echo "see this run's log")")
    warn "$repo: copy-starter.sh exited $rc"
    continue
  fi
  differs=$(sed -n 's/^DIFFERS: \(.*\) exists on .* and differs from the starter$/\1/p' "$BOOT_WORK/copy.err")
  listed=() owned=0
  while IFS= read -r p; do
    [ -n "$p" ] || continue
    if owned_path "$p"; then owned=$((owned + 1)); else listed+=("$p"); fi
  done <<<"$differs"
  line="- \`$repo\`: "
  if [ -n "$url" ]; then line+="starter pull request: $url"; else line+="nothing new to copy"; fi
  if [ ${#listed[@]} -gt 0 ]; then
    line+=". Its history holds no setup commit, so your changes can't be told from the kit's, and only missing files were added. ${#listed[@]} file(s) differ from the starter and were left alone; name the kit commit you set the repo up with to have them updated too (\`bash bootstrap/copy-starter.sh --update --from <kit commit> starter/$tree $CFG_OWNER/$repo\`), or merge by hand: $(printf '`%s`\n' "${listed[@]:0:50}" | paste -sd, - | sed 's/,/, /g')"
  fi
  if [ "$owned" -gt 0 ]; then
    line+=". $owned file(s) the fleet owns or regenerates differ as expected and are not listed"
  fi
  LINES+=("$line")
done
# _agent-guidance and acsi-agentskills pin a file of each other, so the first
# one updated had to wait for the second: run it again to set its pin.
if [ "$DRY_RUN" = 0 ]; then
  for i in "${!LINES[@]}"; do
    for repo in _agent-guidance acsi-agentskills; do
      [[ ${LINES[i]} == "- \`$repo\`:"*"then run this update again"* ]] || continue
      tree=$(kit_tree "$repo"); run_copy --update
      [ "$rc" != 0 ] || grep -q '^LISTED: ' "$BOOT_WORK/copy.err" || LINES[i]+=$'\n'"  - The pin that waited for the other repo is set now, in the same pull request."
    done
  done
fi

# ---- 3. the record pull request
clone_repo "$HOST_FULL" "$BOOT_WORK/host"
DEFAULT=$(default_branch_of "$BOOT_WORK/host")
start_branch "$BOOT_WORK/host" "$DEFAULT" "$RECORD_BRANCH"
mkdir -p "$BOOT_WORK/host/$(dirname "$RECORD_FILE")"
printf '%s\n' "$REF" > "$BOOT_WORK/host/$RECORD_FILE"
RECORD_URL=""
open_pr "$BOOT_WORK/host" "$HOST_FULL" "$DEFAULT" "$RECORD_BRANCH" "Record kit $REF as taken up" \
  "Writes \`$REF\` to \`$RECORD_FILE\`. Merge it once you have worked through the kit-update issue (or decided to skip this version): the weekly kit-update workflow then stops reporting $REF. It changes only that file." \
  "$RECORD_FILE" > "$BOOT_WORK/record.out"
cat "$BOOT_WORK/record.out"
RECORD_URL=$(grep -oE 'https://[^[:space:]]+/pull/[0-9]+' "$BOOT_WORK/record.out" | tail -n 1 || true)

# ---- 4. the one issue
compare="" prev="none yet"
if [ -n "$RECORDED" ]; then
  compare=" ([what changed](https://github.com/$KIT_REPO/compare/$RECORDED...$REF))"
  prev="\`$RECORDED\`"
fi
{
  printf '%s\n## TLDR\n\n' "$MARKER"
  printf 'The adoption kit has a newer version, `%s`, than the one this fleet recorded (%s)%s. The weekly workflow opened what it can; the rest is yours.\n\n' \
    "$REF" "$prev" "$compare"
  printf '## What the workflow did\n\n'
  printf '%s\n' "${LINES[@]}"
  printf -- '- Record pull request (merging it marks `%s` as taken up): %s\n\n' "$REF" "${RECORD_URL:-none opened}"
  cat <<STEPS
## What only you can do

Run these from your kit clone, in order. Each is safe to repeat.

1. Update the clone: the "Update your copy of the kit" block in the kit's [README](https://github.com/$KIT_REPO/blob/$REF/README.md#update-your-copy-of-the-kit). It lists the \`fleet.env\` keys that are new or gone and says which are required.
2. \`bash bootstrap/status.sh\` (with your \`--config\`) names any setup step the newer kit counts as not done.
3. GitHub Apps: compare each App's permissions on its settings page with the kit's [Apps table](https://github.com/$KIT_REPO/blob/$REF/docs/settings-and-apps.md); no script can read them. \`bash bootstrap/verify.sh --only installs\` names an installation that is missing a repo. A workflow cannot read or change either; edit them on each App's settings page and accept new permissions on its installation.
4. New secrets or variables the newer kit needs: \`bash bootstrap/set-secrets.sh\` and \`bash bootstrap/create-environments.sh\` name what is missing.
5. claude.ai routines and local scheduled tasks: the kit's [routines guide](https://github.com/$KIT_REPO/blob/$REF/docs/routines.md) and \`bash bootstrap/install-machine.sh\`.
6. Review and merge each pull request above with a merge commit, and settle the files listed above as needing you.
7. Merge the record pull request.

<sub>Filed by the kit-update workflow (docs/kit-updates.md in the kit). It refreshes this issue each week while a newer kit exists and closes it once the record pull request is merged.</sub>
STEPS
} > "$BOOT_WORK/issue.md"
title="Kit update available: $REF"
payload=$(jq -n --arg t "$title" --rawfile b "$BOOT_WORK/issue.md" --arg l "$LABEL" '{title: $t, body: $b, labels: [$l]}')
if gh_read "repos/$HOST_FULL/labels/$LABEL"; then :
elif [ "$GH_HTTP" = 404 ]; then
  gh_write_api POST "repos/$HOST_FULL/labels" "$(jq -n --arg n "$LABEL" '{name: $n, color: "0e8a16", description: "A newer adoption kit version is available"}')"
else die "could not read the $LABEL label of $HOST_FULL (HTTP $GH_HTTP)"; fi
find_issue
if [ -n "$ISSUE" ]; then
  gh_write_api PATCH "repos/$HOST_FULL/issues/$ISSUE" "$(jq -c 'del(.labels)' <<<"$payload")"
  did "refreshed issue #$ISSUE"
else
  gh_write_api POST "repos/$HOST_FULL/issues" "$payload"
  did "opened the kit-update issue"
fi
finish
