# lib/update_pins.sh: the generated files an update has to rebuild itself.
# Sourced by copy-starter.sh, never run. A pull request that left them to you
# would fail its own checks until you rebuilt them, or could not be pushed.
# Each works on the update's clone, before the commit, and edits
# $W/update.json so the report says what happened.
#
#   update_hook_pin <clone>      _agent-guidance: repos.yml names the
#       registry commit and digest of the skills-bootstrap hook this repo now
#       has. The commit is acsi-agentskills' default branch, or its open
#       update branch kit-update/agent-skills.
#   update_installer_pin <clone> acsi-agentskills: the same for the commit and
#       digest cloud-env-setup.sh fetches _agent-guidance's fleet-memory.sh at.
#       The two repos pin each other, so the first of them to be updated lists
#       its pin, and running its update again sets it (finish_pins).
#   update_actions_lock <clone>  any repo: actions.lock covers the workflows
#       as they now are (gh actions-lock, when it is installed).
#   repin_registry_lock <clone>  acsi-agentskills: skills.lock matches the
#       skills. It pins a commit, so it runs after the update's own commit
#       (pr.sh's AFTER_COMMIT) and makes one more.

UP_HOOK=.claude/hooks/skills-bootstrap.sh
UP_LOCK=.github/workflows/actions.lock
UP_SETUP=scripts/cloud-env-setup.sh
UP_BUNDLED=plugins/acsi-anything-anywhere/hooks/fleet-guidance/fleet-memory.sh
UP_GEN=scripts/generate_skills_lock.py

# up_note <jq filter> [jq args]: edit $W/update.json.
up_note() { local f=$1; shift; jq "$@" "$f" "$W/update.json" > "$W/update.new" && mv "$W/update.new" "$W/update.json"; }
# up_listed <path> <why>: the file needs you. up_done <path>: it no longer does.
up_listed() { up_note '.listed |= (map(select(.path != $p)) + [{path: $p, why: $w}])' --arg p "$1" --arg w "$2"; }
up_done() {
  up_note '.listed |= map(select(.path != $p)) | if (.added + .replaced + .merged | index([$p])) then . else .merged += [$p] end' --arg p "$1"
}

# find_pin <your repo> <its starter folder> <path> <sha256>: sets PIN_REF to a
# commit of that repo whose <path> has that digest, on its default branch or
# its open update branch; fails when neither has it.
find_pin() {
  local r
  [ -d "$W/pin/$1" ] || (clone_repo "$CFG_OWNER/$1" "$W/pin/$1") 2>/dev/null || return 1
  for r in origin/HEAD "origin/kit-update/$2"; do
    PIN_REF=$(git -C "$W/pin/$1" rev-parse -q --verify "$r^{commit}" 2>/dev/null) || continue
    git -C "$W/pin/$1" cat-file -e "$PIN_REF:$3" 2>/dev/null || continue
    [ "$(git -C "$W/pin/$1" show "$PIN_REF:$3" | sha256_stdin)" != "$4" ] || return 0
  done
  PIN_REF=""; return 1
}

update_hook_pin() {
  local dir=$1 sum have
  [ "$NAME" = agent-guidance ] && [ -f "$dir/repos.yml" ] && [ -f "$dir/$UP_HOOK" ] || return 0
  sum=$(sha256_stdin < "$dir/$UP_HOOK")
  have=$(python3 -I -c 'import sys, yaml
print(((yaml.safe_load(open(sys.argv[1], encoding="utf-8")) or {}).get("skills_bootstrap") or {}).get("sha256", ""))' "$dir/repos.yml") \
    || die "could not read repos.yml's skills_bootstrap block"
  [ "$have" != "$sum" ] || return 0
  if ! find_pin acsi-agentskills agent-skills "$UP_HOOK" "$sum"; then
    up_listed repos.yml "its skills_bootstrap pin is for the old skills-bootstrap hook, and your acsi-agentskills does not have the new one yet; update acsi-agentskills, then run this update again, which sets the pin in this pull request"
    return 0
  fi
  python3 -I "$HERE/lib/hook_pin.py" "$dir/repos.yml" "$PIN_REF" "$sum" || die "could not pin the skills-bootstrap hook in repos.yml"
  git -C "$dir" add repos.yml
  up_done repos.yml
  log "pinned the skills-bootstrap hook in repos.yml to acsi-agentskills at ${PIN_REF:0:12}"
}

update_installer_pin() {
  local dir=$1 sum have
  [ "$NAME" = agent-skills ] && [ -f "$dir/$UP_SETUP" ] && [ -f "$dir/$UP_BUNDLED" ] || return 0
  sum=$(sha256_stdin < "$dir/$UP_BUNDLED")
  have=$(python3 -I -B "$HERE/lib/guidance_pins.py" setup-read "$dir/$UP_SETUP" "$REPO $UP_SETUP") || exit 1
  [ "${have#* }" != "$sum" ] || return 0
  if ! find_pin _agent-guidance agent-guidance .claude/hooks/fleet-memory.sh "$sum"; then
    up_listed "$UP_SETUP" "its fleet_pin lines are for the old guidance installer, and your _agent-guidance does not have the new one yet; update _agent-guidance, then run this update again, which sets the pin in this pull request"
    return 0
  fi
  python3 -I -B "$HERE/lib/guidance_pins.py" setup-set "$dir/$UP_SETUP" "$REPO $UP_SETUP" "$PIN_REF" || exit 1
  python3 -I "$HERE/lib/repin.py" "$dir" >/dev/null || die "could not pin the guidance installer in $UP_SETUP (see above)"
  git -C "$dir" add "$UP_SETUP"
  up_done "$UP_SETUP"
  log "pinned the guidance installer in $UP_SETUP to _agent-guidance at ${PIN_REF:0:12}"
}

# finish_pins <clone> <default branch> <branch> <pull request URL>: on an update pull request
# that is still open, set the two pins above once the other repo has the new
# file. Nothing else on the branch is touched.
finish_pins() {
  local dir=$1 default=$2 branch=$3
  echo '{"added": [], "replaced": [], "merged": [], "removed": [], "listed": []}' > "$W/update.json"
  git -C "$dir" checkout --quiet -B "$branch" "origin/$branch"
  update_hook_pin "$dir"
  update_installer_pin "$dir"
  jq -r '.listed[] | "LISTED: \(.path): \(.why)"' "$W/update.json" >&2
  git -C "$dir" diff --cached --quiet || OTHERS_OK=1 open_pr "$dir" "$REPO" "$default" "$branch" "Set the pin that waited for the other repo's update" \
    "The file it names is now on that repo's default branch or its update branch."
  [ "$DRY_RUN" = 1 ] || [ "$(jq '.listed | length' "$W/update.json")" != 0 ] || settle_body "$4"
}

# settle_body <pull request URL>: take the pin that waited out of the
# description and the title's count, now that it is set.
settle_body() {
  local api="repos/$REPO/pulls/${1##*/}"
  gh_read "$api" || { warn "could not read $1 to correct its description (HTTP $GH_HTTP)"; return 0; }
  python3 -I - 3<<<"$GH_OUT" > "$W/pr.json" <<'PY'
import json
import os
import re

pr = json.load(os.fdopen(3, encoding="utf-8"))
body, title = pr.get("body") or "", pr["title"]
body, n = re.subn(r"(?m)^- `[^`\n]+`: .* then run this update again, .*\n?", "", body)
if n:
    def less(m):
        return f"{int(m[1]) - n}{m[2]}"
    body = re.sub(r"(\d+)( file\(s\) need you\.)", less, body, count=1)
    title = re.sub(r"(?<= \()(\d+)( need you\)$)", less, title)
    title = title.removesuffix(" (0 need you)")
    if " 0 file(s) need you." in body:
        body = re.sub(r"(?s)\n## Files that need you\n.*?(?=\n## |\nReview every file)", "", body, count=1)
    print(json.dumps({"title": title, "body": body}))
PY
  [ -s "$W/pr.json" ] || return 0
  "$GH" api -X PATCH "$api" --input "$W/pr.json" >/dev/null 2>"$BOOT_WORK/err" \
    || warn "could not correct the description of $1 (HTTP $(_status_from "$BOOT_WORK/err"))"
}

update_actions_lock() {
  local dir=$1 why="the workflows changed; rebuild it with bootstrap/regenerate.sh actions-lock once this is merged"
  [ -f "$dir/$UP_LOCK" ] || return 0
  git -C "$dir" diff --cached --quiet -- .github/workflows .github/actions \
    && [ "$(jq --arg p "$UP_LOCK" 'any(.listed[]; .path == $p)' "$W/update.json")" = false ] && return 0
  if ! (cd "$dir" && "$GH" actions-lock --help) >/dev/null 2>&1; then
    # An unlisted lock came from the kit whole, with the kit's workflows.
    [ "$(jq --arg p "$UP_LOCK" 'any(.listed[], (.merged[] | {path: .}); .path == $p)' "$W/update.json")" = false ] \
      || up_listed "$UP_LOCK" "$why, or install gh actions-lock first (gh extension install github/gh-actions-lock) and the update does it"
    return 0
  fi
  if ! (cd "$dir" && "$GH" actions-lock --verify) >/dev/null 2>&1 \
      && ! (cd "$dir" && "$GH" actions-lock --no-narrow) >"$BOOT_WORK/al.out" 2>&1; then
    tail -n 20 "$BOOT_WORK/al.out" >&2
    up_listed "$UP_LOCK" "gh actions-lock --no-narrow failed on it; $why"
    return 0
  fi
  git -C "$dir" diff --quiet -- "$UP_LOCK" || { git -C "$dir" add "$UP_LOCK"; log "rebuilt $UP_LOCK for the workflows as they now are"; }
  [ "$(jq --arg p "$UP_LOCK" 'any(.listed[]; .path == $p)' "$W/update.json")" = false ] \
    && git -C "$dir" diff --cached --quiet -- "$UP_LOCK" || up_done "$UP_LOCK"
}

# registry_lock_ours <clone>: whether its skills.lock pins a commit of its own
# (setup's skills-locks task ran), so --repin can move it on.
registry_lock_ours() {
  [ "$NAME" = agent-skills ] && [ -f "$1/$UP_GEN" ] && [ -f "$1/skills.lock" ] \
    && git -C "$1" cat-file -e "$(jq -r '.ref // ""' "$1/skills.lock")^{commit}" 2>/dev/null
}
repin_registry_lock() {
  local dir=$1
  registry_lock_ours "$dir" || return 0
  (cd "$dir" && python3 -I "$UP_GEN" --check-current) >/dev/null 2>&1 && return 0
  if ! (cd "$dir" && python3 -I "$UP_GEN" --repin) >"$BOOT_WORK/repin.out" 2>&1; then
    tail -n 20 "$BOOT_WORK/repin.out" >&2
    die "could not rebuild skills.lock for the updated skills (see above)"
  fi
  git -C "$dir" add skills.lock
  git -C "$dir" diff --cached --quiet && return 0
  GIT_AUTHOR_NAME=$KIT_GIT_NAME GIT_AUTHOR_EMAIL=$KIT_GIT_EMAIL GIT_COMMITTER_NAME=$KIT_GIT_NAME GIT_COMMITTER_EMAIL=$KIT_GIT_EMAIL \
    git -C "$dir" commit --quiet -m "Pin skills.lock to the updated skills" || die "the skills.lock commit was refused (a hook?)"
  log "rebuilt skills.lock in a commit of its own"
}
