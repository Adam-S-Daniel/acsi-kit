#!/usr/bin/env bash
# copy-starter.sh [--config fleet.env] [--dry-run] [--force | --missing-only | --update] [--from <kit commit>] [--no-pr | --pr-only] <starter-subdir> <owner/repo>
#
# Copies one exported starter tree (for example starter/agent-guidance, the
# export of _agent-guidance) into your repo through a pull request:
#
#   1. copies the tree to a temp dir (deleted on exit), keeping symlinks
#      (each must be relative and stay inside the tree) and skipping caches
#      and local junk (__pycache__/, *.pyc, .pytest_cache/, node_modules/,
#      .DS_Store);
#   2. gives it your names with lib/substitute.py, in text and in file and
#      folder names: every form of the invented owners the export wrote
#      (example-adopter, EXAMPLE_ADOPTER, example_adopter -> OWNER;
#      example-adopter-two and its forms -> OWNER_TWO; Example Adopter and
#      <your name> -> OWNER_NAME), the login of the App that opens the loop's
#      pull requests -> <APP_NAME_PREFIX>-eval-improve[bot], and the waiting feed's placeholder commit
#      identity 0+example-adopter@users.noreply.github.com -> your own
#      <id>+<login>@users.noreply.github.com, the id read from GitHub. A tree
#      that names the second owner is refused while OWNER_TWO is unset;
#   2b. sizes a skills-evals tree for CLAUDE_PLAN with lib/plan_sizing.py:
#      the eval budget's claude_plan, a 5-hour stop on Max 5x, and an
#      estimate of what the loop's own tasks use. It refuses Pro, because
#      evals need Max 5x or Ultra (docs/before-you-start.md#which-plan);
#   2c. writes TIME_ZONE into _agent-guidance's scripts/base-md-merge-window.yml
#      (the one `timezone: UTC` line the export ships) and skills-evals'
#      explorer/display.json (its one "time_zone": "UTC") with
#      lib/time_zone.py, and refuses when TIME_ZONE is unset or that text is
#      not there once. The explorer's pages are built from display.json, and
#      the repo's CI fails when they differ from a build, so for skills-evals
#      it then rebuilds them (npm ci and node build.js in explorer/, which
#      needs node and npm) unless TIME_ZONE is UTC;
#   2d. refreshes, with lib/staged_generated.py, agent-guidance's
#      eval-coverage.yml section bytes (a name of another length changes a
#      section's size, and that repo's CI checks them) and drops the
#      registry's skills_waivers.yml entries for skills not in this copy
#      (the census fails on a waiver that matches nothing);
#   2e. for skills-evals, names your _agent-guidance default branch's commit in
#      .github/workflows/scheduled-run-health.yml and starts its schedule
#      (lib/run_health.sh; the edit regenerate.sh run-health-sha makes), and
#      lists that repo's guidance sections (lib/guidance_ids.py), which the
#      starter's required check compares with it;
#   2f. re-pins, with lib/repin.py, each sha256 that names a file of the same
#      tree, because step 2 changed that file's bytes (the digest of the
#      bundled fleet-memory.sh in agent-skills' scripts/cloud-env-setup.sh,
#      and the one docs/codex-cloud.md pins in agent-guidance). It stays the
#      last step that changes the staged tree;
#   3. clones <owner/repo> and refuses, listing the paths, when a file
#      already on the default branch differs from the starter's, unless
#      --force. The one exception is a README.md that is still byte for byte
#      the one create-repos.sh wrote (it ends with a marker line). With
#      --missing-only it does not refuse: it copies only the files the repo
#      lacks (and that README.md), lists each differing file on stderr as
#      `DIFFERS: <path> exists on <branch> and differs from the starter`, and
#      exits 0;
#   3b. --update brings a repo filled from an older kit up to this one. For
#      each file it compares what the kit gave the repo, what the repo holds
#      now and what the kit ships today (lib/three_way.py): files you never
#      changed get the new version, files both changed are merged line by
#      line, and the ones that need you are left alone and listed as
#      `LISTED: <path>: <why>` and in the pull request. It reads the first of
#      the three from the repo's history. When the setup pull request was
#      squashed that is gone: --from <kit commit> rebuilds it from the kit's
#      own history, at the commit you set the repo up with. It refuses (exit
#      1) when the repo holds optional content this kit copy does not have
#      yet, naming the add-content.sh command, and exits 3 when it finds no
#      base. Its branch is kit-update/<folder name>; an open pull request
#      there is left as it is, since you may have worked on it. It rebuilds
#      the generated files its own checks read (lib/update_pins.sh):
#      actions.lock, when gh actions-lock is installed, the hook's pin in
#      _agent-guidance's repos.yml, and acsi-agentskills' skills.lock and
#      its pin of the guidance installer. Those two repos pin each other, so
#      update both, then run the first one again: its open pull request gets
#      the pin that waited, and nothing else. kit-update.sh does all that;
#   4. commits on branch starter/<folder name>, pushes it without force
#      (never the default branch), checks the commit is on the remote branch
#      with git merge-base --is-ancestor, and opens a pull request with gh.
#
# setup-base.sh splits step 4: --no-pr pushes the branch and opens nothing,
# regenerate.sh --starters then adds the pins to it, and --pr-only skips steps
# 1 to 3 and opens the pull request for the branch as it is.
#
# Idempotent: nothing new to copy means no commit; an open pull request for
# the branch is reused. --dry-run clones and reports what would change, and
# commits, pushes and opens nothing. Nested .git entries and special files are
# refused. Needs: git, gh, jq, python3, and for skills-evals node and npm
# (2c). Git must be able to push to
# github.com (for example after `gh auth setup-git`).

set -euo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=lib/common.sh
. "$HERE/lib/common.sh"
# shellcheck source=lib/pr.sh
. "$HERE/lib/pr.sh"
# shellcheck source=lib/run_health.sh
. "$HERE/lib/run_health.sh"
# shellcheck source=lib/update_pins.sh
. "$HERE/lib/update_pins.sh"

FORCE=0 MISSING_ONLY=0 UPDATE=0 FROM="" NO_PR=0 PR_ONLY=0
parse_common_args "$@"
set -- "${REST_ARGS[@]}"
POS=()
while [ $# -gt 0 ]; do
  case $1 in
    --force) FORCE=1; shift ;;
    --missing-only) MISSING_ONLY=1; shift ;;
    --update) UPDATE=1; shift ;;
    --from) [ $# -ge 2 ] || die "--from needs a commit of the kit"; FROM=$2; shift 2 ;;
    --no-pr) NO_PR=1; shift ;;
    --pr-only) PR_ONLY=1; shift ;;
    -*) die "unknown option: $1" ;;
    *) POS+=("$1"); shift ;;
  esac
done
[ "$FORCE$MISSING_ONLY" != 11 ] || die "--missing-only and --force cannot be combined"
[ "$UPDATE" = 0 ] || [ "$FORCE$MISSING_ONLY$NO_PR$PR_ONLY" = 0000 ] || die "--update cannot be combined with --force, --missing-only, --no-pr or --pr-only"
[ -z "$FROM" ] || [ "$UPDATE" = 1 ] || die "--from goes with --update"
[[ -z $FROM || $FROM =~ ^[0-9a-f]{7,40}$ ]] || die "--from must be a commit sha of the kit (7 to 40 hex digits)"
[ "$PR_ONLY" = 0 ] || [ "$FORCE$MISSING_ONLY$NO_PR" = 000 ] || die "--pr-only takes no other option"
[ ${#POS[@]} = 2 ] || { usage; die "give a starter folder and an owner/repo"; }
SRC=${POS[0]} REPO=${POS[1]}
require_tools git jq python3 "$GH"
load_config "$CONFIG"

[ -d "$SRC" ] || die "not a folder: $SRC"
SRC=$(cd "$SRC" && pwd -P)
NAME=$(basename "$SRC")
[[ $NAME =~ ^[a-z0-9][a-z0-9._-]{0,62}$ ]] || die "the starter folder name must be lowercase letters, digits, . _ -"
[[ $REPO =~ ^([A-Za-z0-9][A-Za-z0-9-]{0,38})/([A-Za-z0-9._-]{1,100})$ ]] || die "the repo must be owner/name"
[ "${BASH_REMATCH[1],,}" = "${CFG_OWNER,,}" ] || die "the repo's owner is not OWNER in fleet.env"
REPO_NAME=${BASH_REMATCH[2]}
# Caches and local junk never leave the machine: a .pyc embeds local absolute
# paths. They are pruned from every check below and from the copy.
JUNK=( \( -name __pycache__ -o -name .pytest_cache -o -name node_modules -o -name '*.pyc' -o -name .DS_Store \) -prune -o )
[ -n "$(find "$SRC" "${JUNK[@]}" -name .git -print | head -n 1)" ] && die "the starter folder contains a .git entry"
[ -n "$(find "$SRC" "${JUNK[@]}" ! -type f ! -type d ! -type l -print | head -n 1)" ] && die "the starter folder contains a special file"
[ -n "$(find "$SRC" "${JUNK[@]}" -type f -print | head -n 1)" ] || die "the starter folder has no files"
# A symlink is kept (git stores it as a link) only when it is relative and
# resolves inside the tree, so the copy can never point outside your repo.
while IFS= read -r -d '' l; do
  t=$(readlink "$l")
  case $t in /*) die "the symlink ${l#"$SRC"/} is absolute" ;; esac
  # os.path.realpath, not realpath -m (GNU only): resolves what exists, keeps the rest.
  real=$(python3 -I -c 'import os, sys; print(os.path.realpath(os.path.join(sys.argv[1], sys.argv[2])))' "$(dirname "$l")" "$t")
  case $real/ in "$SRC"/*) ;; *) die "the symlink ${l#"$SRC"/} points outside the starter folder" ;; esac
done < <(find "$SRC" "${JUNK[@]}" -type l -print0)

W="$BOOT_WORK/w"
mkdir -p "$W"
BRANCH="starter/$NAME"
# starter_body <files>: the pull request's description.
starter_body() {
  printf 'Adds the %s tree of the adoption kit: an export of the owner'"'"'s real repo, with the kit'"'"'s invented names replaced by yours from fleet.env (bootstrap/lib/substitute.py). %s file(s).\n\nReview every file, above all anything under .github/workflows/, before merging. Merge it with a merge commit, not a squash or a rebase: generated files in your repos pin commits of these starter branches, and only a merge commit keeps them. The kit'"'"'s export/REGENERATE.md lists the generated files bootstrap/regenerate.sh rebuilds.' \
    "$NAME" "$1"
}
if [ "$PR_ONLY" = 1 ]; then
  clone_repo "$REPO" "$W/repo"
  DEFAULT=$(default_branch_of "$W/repo")
  git -C "$W/repo" rev-parse -q --verify "refs/remotes/origin/$BRANCH" >/dev/null \
    || die "$REPO has no $BRANCH branch to open a pull request for: run copy-starter.sh without --pr-only first"
  start_branch "$W/repo" "$DEFAULT" "$BRANCH"
  n=$(git -C "$W/repo" diff --name-only "origin/$DEFAULT...HEAD" | wc -l | tr -d ' ')
  open_pr "$W/repo" "$REPO" "$DEFAULT" "$BRANCH" "Add the $NAME starter files" "$(starter_body "$n")"
  finish; exit 0
fi

# old_stage: $W/old, the starter as the kit commit $FROM staged it, for a repo
# whose history no longer holds the setup commit.
old_stage() {
  git -C "$KIT" cat-file -e "$FROM^{commit}" 2>/dev/null || die "--from $FROM is not a commit of this kit clone ($KIT); git -C $KIT fetch origin may bring it"
  git -C "$KIT" cat-file -e "$FROM:starter/$NAME" 2>/dev/null || die "the kit at $FROM has no starter/$NAME"
  mkdir -p "$W/old"
  git -C "$KIT" archive "$FROM" "starter/$NAME" | tar -x -C "$W/old" --strip-components=2
  { python3 -I "$HERE/lib/substitute.py" "$W/old" --owner "$CFG_OWNER" "${two[@]}" \
      --name "$CFG_OWNER_NAME" --loop-bot "$CFG_APP_NAME_PREFIX-${LOOP_APP}[bot]" "${noreply[@]}" \
    && python3 -I "$HERE/lib/plan_sizing.py" "$W/old" --plan "$CFG_CLAUDE_PLAN" \
    && python3 -I "$HERE/lib/time_zone.py" "$W/old" --zone "$CFG_TIME_ZONE" \
    && python3 -I "$HERE/lib/staged_generated.py" "$W/old" --repo-name "${REPO#*/}" \
    && python3 -I "$HERE/lib/repin.py" "$W/old"; } > /dev/null || die "could not rebuild the starter of kit $FROM (see above)"
}
# update_body: the update pull request's description, from $W/update.json.
update_body() {
  python3 -I - "$W/update.json" "$NAME" <<'PY'
import json
import sys

r = json.load(open(sys.argv[1], encoding="utf-8"))
n = {k: len(r[k]) for k in ("added", "replaced", "merged", "removed", "listed")}


def shown(paths, limit=100):
    more = len(paths) - limit
    return "\n".join(f"- {p}" for p in paths[:limit]) + (f"\n- and {more} more" if more > 0 else "")


code = lambda p: "`" + p.replace("`", "'") + "`"  # noqa: E731
print(f"Brings this repo up to a newer adoption kit ({sys.argv[2]}): {n['added']} file(s) added, {n['replaced']} replaced "
      f"that you never changed, {n['merged']} with your changes and the kit's both kept, and {n['removed']} removed "
      f"that the kit no longer ships. {n['listed']} file(s) need you.")
if r["listed"]:
    print("\n## Files that need you\n\nThese were left as they are. Compare each with the kit's copy, on this branch or after the merge:\n")
    print(shown([f"{code(x['path'])}: {x['why']}" for x in r["listed"]]))
if r["merged"]:
    print("\n## Files with both changes\n\n" + shown([code(p) for p in r["merged"]]))
if r["removed"]:
    print("\n## Removed\n\n" + shown([code(p) for p in r["removed"]]))
print("\nReview every file, above all anything under .github/workflows/, before merging. Merge it with a merge commit, "
      "not a squash or a rebase: the next update reads this branch's history to tell your changes from the kit's.")
PY
}
# update_report: the lists in $W/update.json, one path a line, and the counts.
update_report() {
  local k
  for k in added replaced merged removed; do
    jq -r --arg k "$k" '.[$k][] | "\($k): \(.)"' "$W/update.json"
  done
  jq -r '.listed[] | "LISTED: \(.path): \(.why)"' "$W/update.json" >&2
  log "$(jq -r '"\(.added | length) added, \(.replaced | length) replaced, \(.merged | length) merged, \(.removed | length) removed, \(.listed | length) need you"' "$W/update.json")"
}
# update_repo: --update, on the staged starter and the fresh clone.
update_repo() {
  local G=(git -C "$W/repo") default branch="kit-update/$NAME" rc=0 missing url gh_list base=() n
  default=$(default_branch_of "$W/repo")
  # An update must not take away content you chose: this kit copy has to hold it.
  missing=$(comm -23 \
    <(python3 -I -B "$HERE/lib/content.py" present --kit "$KIT" --tree "$NAME" --repo "$W/repo" | LC_ALL=C sort) \
    <(python3 -I -B "$HERE/lib/content.py" present --kit "$KIT" --tree "$NAME" --repo "$W/stage" | LC_ALL=C sort) | paste -sd, -)
  [ -z "$missing" ] || die "$REPO holds optional content that this kit copy does not: $missing. Put it in first, or the update would take it out: bash bootstrap/add-content.sh$(config_arg) --items $missing"
  if "${G[@]}" rev-parse -q --verify "refs/remotes/origin/$branch" >/dev/null \
      && ! "${G[@]}" merge-base --is-ancestor "origin/$branch" "origin/$default"; then
    gh_list=$("$GH" pr list --repo "$REPO" --head "$branch" --state open --json url 2>"$BOOT_WORK/err") \
      || die "could not list pull requests of $REPO (HTTP $(_status_from "$BOOT_WORK/err"))"
    url=$(jq -r '.[0].url // empty' <<<"$gh_list")
    [ -n "$url" ] || die "$REPO has a branch $branch that was never merged and has no open pull request; delete it to get a new update (gh api -X DELETE repos/$REPO/git/refs/heads/$branch), then run this again"
    finish_pins "$W/repo" "$default" "$branch" "$url"
    skip "pull request already open: $url. Merge it, or close it and delete its branch, before the next update"
    return 0
  fi
  if [ -n "$FROM" ]; then old_stage; base=(--base "$W/old"); fi
  kit_git_identity
  GIT_AUTHOR_NAME=$KIT_GIT_NAME GIT_AUTHOR_EMAIL=$KIT_GIT_EMAIL GIT_COMMITTER_NAME=$KIT_GIT_NAME GIT_COMMITTER_EMAIL=$KIT_GIT_EMAIL \
    python3 -I "$HERE/lib/three_way.py" --repo "$W/repo" --ref "origin/$default" --stage "$W/stage" --name "$NAME" "${base[@]}" > "$W/update.json" || rc=$?
  if [ "$rc" = 3 ]; then
    printf 'ERROR: %s\n' "$REPO's history has no commit titled \"Add the $NAME starter files\", so it can't tell your changes from the kit's. If that pull request was squashed, name the kit commit you set the repo up with: --update --from <kit commit>" >&2
    exit 3
  fi
  [ "$rc" = 0 ] || die "could not compare the three versions (see above)"
  "${G[@]}" checkout --quiet -B "$branch" "origin/$default"
  if [ "$(jq -r .tree "$W/update.json")" = "$("${G[@]}" rev-parse 'HEAD^{tree}')" ]; then
    update_report
    skip "$REPO: nothing to update"; return 0
  fi
  "${G[@]}" read-tree --reset -u "$(jq -r .tree "$W/update.json")"
  update_hook_pin "$W/repo"
  update_installer_pin "$W/repo"
  update_actions_lock "$W/repo"
  ! registry_lock_ours "$W/repo" || up_note '.listed |= map(select(.path != "skills.lock"))'
  update_report
  # The commit gets the kit's whole starter as a second parent: the next
  # update's base. Git reads the second parent of a commit from MERGE_HEAD.
  jq -r .kit "$W/update.json" > "$W/repo/.git/MERGE_HEAD"
  n=$(jq '.listed | length' "$W/update.json")
  AFTER_COMMIT=repin_registry_lock \
  open_pr "$W/repo" "$REPO" "$default" "$branch" "Update the $NAME files to a newer kit$([ "$n" = 0 ] || printf ' (%s need you)' "$n")" "$(update_body)"
}

# ---- stage: copy and give it your names, outside the clone
cp -a "$SRC" "$W/stage"
junk=$(find "$W/stage" \( -name __pycache__ -o -name .pytest_cache -o -name node_modules -o -name '*.pyc' -o -name .DS_Store \) -prune -print | wc -l | tr -d ' ')
find "$W/stage" \( -name __pycache__ -o -name .pytest_cache -o -name node_modules -o -name '*.pyc' -o -name .DS_Store \) -prune -exec rm -rf {} +
[ "$junk" = 0 ] || log "skipped $junk cache or junk path(s) (__pycache__, *.pyc, .pytest_cache, node_modules, .DS_Store)"
noreply=()
if grep -rqlF '0+example-adopter@users.noreply.github.com' "$W/stage"; then
  gh_read_or_die "users/$CFG_OWNER" "your GitHub account $CFG_OWNER"
  uid=$(printf '%s' "$GH_OUT" | jq -r '.id // empty')
  [[ $uid =~ ^[1-9][0-9]{0,11}$ ]] || die "$CFG_OWNER has no numeric id"
  noreply=(--noreply "$uid+$CFG_OWNER@users.noreply.github.com")
fi
two=()
[ -z "$CFG_OWNER_TWO" ] || two=(--owner-two "$CFG_OWNER_TWO")
python3 -I "$HERE/lib/substitute.py" "$W/stage" --owner "$CFG_OWNER" "${two[@]}" \
  --name "$CFG_OWNER_NAME" --loop-bot "$CFG_APP_NAME_PREFIX-${LOOP_APP}[bot]" "${noreply[@]}" > "$BOOT_WORK/subst.log" \
  || die "could not give the starter your names (see above)"
log "gave the starter your names in $(grep -c '^filled: ' "$BOOT_WORK/subst.log" || true) file(s)"
python3 -I "$HERE/lib/plan_sizing.py" "$W/stage" --plan "$CFG_CLAUDE_PLAN" \
  || die "could not size the starter for CLAUDE_PLAN=$CFG_CLAUDE_PLAN (see above)"
require_time_zone
python3 -I "$HERE/lib/time_zone.py" "$W/stage" --zone "$CFG_TIME_ZONE" \
  || die "could not write TIME_ZONE=$CFG_TIME_ZONE into the starter (see above)"
# The explorer's committed pages embed display.json's zone: rebuild them from it,
# with the versions explorer/package-lock.json pins, so they match what the
# repo's CI builds (npm run check). UTC is the zone they were built with.
if [ -f "$W/stage/explorer/display.json" ] && [ "$CFG_TIME_ZONE" != UTC ]; then
  command -v node >/dev/null 2>&1 && command -v npm >/dev/null 2>&1 \
    || die "node and npm are needed to rebuild the explorer pages for TIME_ZONE=$CFG_TIME_ZONE (install Node.js 20 or later)"
  ( cd "$W/stage/explorer" && npm ci --ignore-scripts --no-audit --no-fund --silent >/dev/null \
      && node build.js >/dev/null && node build.js --check >/dev/null ) \
    || die "could not rebuild the explorer pages for TIME_ZONE=$CFG_TIME_ZONE (run npm ci and node build.js in explorer/ to see why)"
  rm -rf "$W/stage/explorer/node_modules"
  log "rebuilt the explorer pages for TIME_ZONE=$CFG_TIME_ZONE"
fi
# The generated values the names above can change: eval-coverage.yml's section
# bytes (agent-guidance's CI checks them) and the registry's waivers for
# skills this copy does not have (its conformance census fails a stale one).
python3 -I "$HERE/lib/staged_generated.py" "$W/stage" --repo-name "${REPO#*/}" \
  || die "could not refresh the starter's generated values (see above)"
# skills-evals' first pull request carries its pin of your _agent-guidance and
# the daily schedule that waits for it, the same edit regenerate.sh
# run-health-sha makes, so no second pull request is needed. Without a readable
# _agent-guidance the placeholder stays, and that task fills it in later.
if [ "$NAME" = "$EVALS_REPO" ] && [ -f "$W/stage/$RH" ]; then
  if GIT_TERMINAL_PROMPT=0 git clone --quiet --depth 1 "$GIT_BASE/$CFG_OWNER/_agent-guidance.git" "$W/ag" 2>"$BOOT_WORK/err" \
      && [ -f "$W/ag/.github/workflows/scheduled-run-health-reusable.yml" ] \
      && AG_SHA=$(git -C "$W/ag" rev-parse HEAD); then
    edit_run_health "$W/stage"
    log "pinned $RH to $CFG_OWNER/_agent-guidance at ${AG_SHA:0:12}"
    # Its required check compares its section list with that repo's, which
    # holds the sections you chose or wrote (lib/guidance_ids.py).
    if [ -f "$W/stage/tool/test/guidance-ids.json" ] && [ -f "$W/ag/agents-md/eval-coverage.yml" ]; then
      python3 -I "$HERE/lib/guidance_ids.py" "$W/stage" "$W/ag/agents-md/eval-coverage.yml" \
        || die "could not list your guidance sections in the starter (see above)"
      log "listed the guidance sections of $CFG_OWNER/_agent-guidance"
    fi
  else
    warn "could not read $CFG_OWNER/_agent-guidance's scheduled-run-health reusable workflow, so $RH keeps its placeholder; once this is merged, run bootstrap/regenerate.sh$(config_arg) run-health-sha"
  fi
fi
# Last of the steps that change the staged tree: a pin is the digest of the
# file as every step above left it.
python3 -I "$HERE/lib/repin.py" "$W/stage" \
  || die "could not re-pin the starter's digests (see above)"

# ---- clone and compare with the default branch
clone_repo "$REPO" "$W/repo"
if [ "$UPDATE" = 1 ]; then
  update_repo
  finish; exit 0
fi
G=(git -C "$W/repo")
DEFAULT=$(default_branch_of "$W/repo")
NEW=() SAME=() CONFLICT=() GENERATED=()
same_as_default() { # rel staged-path
  if [ -L "$2" ]; then
    [ "$("${G[@]}" cat-file -t "origin/$DEFAULT:$1" 2>/dev/null)" = blob ] \
      && [ "$("${G[@]}" ls-tree "origin/$DEFAULT" -- "$1" | cut -d' ' -f1)" = 120000 ] \
      && [ "$("${G[@]}" cat-file -p "origin/$DEFAULT:$1")" = "$(readlink "$2")" ]
  else
    "${G[@]}" show "origin/$DEFAULT:$1" | cmp -s - "$2"
  fi
}
while IFS= read -r -d '' f; do
  rel=${f#"$W/stage/"}
  if "${G[@]}" cat-file -e "origin/$DEFAULT:$rel" 2>/dev/null; then
    if same_as_default "$rel" "$f"; then SAME+=("$rel")
    elif [ "$rel" = README.md ] && is_known_repo "$REPO_NAME" \
        && "${G[@]}" show "origin/$DEFAULT:$rel" | cmp -s - <(generated_readme "$REPO_NAME"); then
      GENERATED+=("$rel")
    else CONFLICT+=("$rel"); fi
  else
    NEW+=("$rel")
  fi
done < <(find "$W/stage" \( -type f -o -type l \) -print0 | sort -z)

[ ${#SAME[@]} = 0 ] || skip "$REPO already has ${#SAME[@]} of the starter's files, identical"
if [ ${#CONFLICT[@]} -gt 0 ]; then
  if [ "$MISSING_ONLY" = 1 ]; then
    for p in "${CONFLICT[@]}"; do printf 'DIFFERS: %s exists on %s and differs from the starter\n' "$p" "$DEFAULT" >&2; done
    CONFLICT=()
  elif [ "$FORCE" = 1 ]; then
    for p in "${CONFLICT[@]}"; do warn "--force: replacing $p, which differs on $DEFAULT"; done
  else
    for p in "${CONFLICT[@]}"; do printf 'REFUSED: %s exists on %s and differs from the starter\n' "$p" "$DEFAULT" >&2; done
    die "${#CONFLICT[@]} file(s) would be overwritten; merge them by hand or pass --force"
  fi
fi
CHANGE=("${NEW[@]}" "${GENERATED[@]}" "${CONFLICT[@]}")
log "new: ${#NEW[@]} file(s)"
for p in "${GENERATED[@]}"; do log "replacing: $p (still the README create-repos.sh wrote)"; done
if [ ${#CHANGE[@]} = 0 ]; then
  finish; exit 0
fi

start_branch "$W/repo" "$DEFAULT" "$BRANCH"
for p in "${CHANGE[@]}"; do
  mkdir -p "$W/repo/$(dirname "$p")"
  rm -f "$W/repo/$p"
  cp -a "$W/stage/$p" "$W/repo/$p"
done
# A starter branch from an earlier run can already hold some of these files,
# so the commit has fewer than the count above: say so.
"${G[@]}" add -A -- "${CHANGE[@]}"
left=$("${G[@]}" diff --cached --name-only | wc -l | tr -d ' ')
[ "$left" = ${#CHANGE[@]} ] || log "$(( ${#CHANGE[@]} - left )) of these are already on the branch $BRANCH, so the commit has $left file(s)"
open_pr "$W/repo" "$REPO" "$DEFAULT" "$BRANCH" "Add the $NAME starter files" "$(starter_body "${#CHANGE[@]}")" "${CHANGE[@]}"
finish
