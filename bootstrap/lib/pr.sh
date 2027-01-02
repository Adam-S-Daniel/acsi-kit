# lib/pr.sh: commit a clone's changes on a branch and open a pull request.
# Sourced after lib/common.sh, never run. Used by copy-starter.sh and
# regenerate.sh. Never pushes to a default branch and never forces a push.
#
#   start_branch <clone dir> <default branch> <branch>
#       check out <branch>: the remote branch of that name if a previous run
#       pushed one (its pull request may be open), else a new one from the
#       default branch. Make the changes after this.
#   open_pr <clone dir> <owner/repo> <default branch> <branch> <title> <body> <path>...
#       stage exactly <path>... (git add -A, so a deletion is staged too),
#       commit (refusing if a hook refused) as OWNER_NAME and the signed-in
#       account's GitHub noreply address (kit_git_identity), never as git's own
#       user.name and user.email, push HEAD:refs/heads/<branch> without
#       force, check the commit is on the remote branch with
#       git merge-base --is-ancestor (a refused commit can still let a push
#       succeed), and open a pull request unless one is open for the branch,
#       printing its URL. In a dry run it commits nothing and prints what it
#       would do. It refuses a branch that already holds a commit authored or
#       committed under another email than the kit's (an older kit's commit
#       under git's own identity, say): reusing it would publish that
#       identity. GitHub's own committer address, noreply@github.com (the
#       "Update branch" button), is allowed, and OTHERS_OK=1 allows any (a
#       pull request its owner has worked on). With NO_PR=1 it stops after the
#       push: copy-starter.sh --no-pr and regenerate.sh --starters build a
#       starter branch in several commits, and copy-starter.sh --pr-only opens
#       its pull request once it is whole. With no <path> it stages nothing.
#       AFTER_COMMIT names a function to run on <clone dir> between the commit
#       and the push, which may add commits of its own (copy-starter.sh
#       --update: a lock that pins the commit just made).

start_branch() {
  local dir=$1 default=$2 branch=$3 G=(git -C "$1")
  [ "$branch" != "$default" ] || die "refusing: the branch would be the default branch"
  if "${G[@]}" ls-remote --exit-code --heads origin "$branch" >/dev/null 2>&1; then
    "${G[@]}" fetch --quiet origin "+refs/heads/$branch:refs/remotes/origin/$branch"
    "${G[@]}" checkout --quiet -B "$branch" "origin/$branch"
  else
    "${G[@]}" checkout --quiet -B "$branch" "origin/$default"
  fi
}

open_pr() {
  local dir=$1 repo=$2 default=$3 branch=$4 title=$5 body=$6; shift 6
  local G=(git -C "$dir") base sha open url ids others
  [ "$("${G[@]}" rev-parse --abbrev-ref HEAD)" = "$branch" ] || die "open_pr: not on $branch (call start_branch first)"
  kit_git_identity
  ids=$("${G[@]}" log --format='%ae%n%ce' "origin/$default..HEAD") || die "could not read the commits on $branch"
  others=$(grep -vxF -e "$KIT_GIT_EMAIL" -e noreply@github.com <<<"$ids" || true)
  [ -z "$others" ] || [ "${OTHERS_OK:-0}" = 1 ] || die "$repo's branch $branch holds a commit made under another identity than the kit's ($KIT_GIT_NAME and your noreply address), likely by an older kit under git's own user.name and user.email; merging it would publish that for good. Close its pull request if one is open, delete the branch (gh api -X DELETE repos/$repo/git/refs/heads/$branch), then run this again"
  [ $# = 0 ] || "${G[@]}" add -A -- "$@"
  if "${G[@]}" diff --cached --quiet; then
    if [ -z "$("${G[@]}" rev-list "origin/$default..HEAD" 2>/dev/null)" ]; then
      skip "$repo: nothing to propose ($branch would equal $default)"; return 0
    fi
    log "branch $branch already carries these changes"
  elif [ "$DRY_RUN" = 1 ]; then
    kit_git_identity
    WRITES=$((WRITES + 1))
    printf 'DRY-RUN: git commit on %s (%s) as %s, then git push origin HEAD:refs/heads/%s\n' \
      "$branch" "$("${G[@]}" diff --cached --name-only | wc -l | tr -d ' ') file(s)" "$KIT_GIT_NAME <$KIT_GIT_EMAIL>" "$branch"
  else
    kit_git_identity
    base=$("${G[@]}" rev-parse HEAD)
    GIT_AUTHOR_NAME=$KIT_GIT_NAME GIT_AUTHOR_EMAIL=$KIT_GIT_EMAIL GIT_COMMITTER_NAME=$KIT_GIT_NAME GIT_COMMITTER_EMAIL=$KIT_GIT_EMAIL \
      "${G[@]}" commit --quiet -m "$title" -m "$body" || die "the commit was refused (a hook?)"
    sha=$("${G[@]}" rev-parse HEAD)
    [ "$sha" != "$base" ] || die "no commit was made"
    [ "$("${G[@]}" rev-parse --abbrev-ref HEAD)" = "$branch" ] || die "not on $branch"
    if [ -n "${AFTER_COMMIT:-}" ]; then "$AFTER_COMMIT" "$dir"; sha=$("${G[@]}" rev-parse HEAD); fi
    WRITES=$((WRITES + 1))
    GIT_TERMINAL_PROMPT=0 "${G[@]}" push --quiet origin "HEAD:refs/heads/$branch" 2>"$BOOT_WORK/err" \
      || die "the push to $branch failed. git said:
$(tail -n 20 "$BOOT_WORK/err" | sed 's/^/    /')
If a hook of the repo refused it, fix what it names, then run this again. If GitHub refused it, check that \`gh auth status\` shows the owner and run \`gh auth setup-git\`; a branch that adds .github/workflows/ files needs the token's workflow scope: gh auth refresh -h github.com -s workflow; bash bootstrap/preflight.sh$(config_arg) checks these"
    "${G[@]}" fetch --quiet origin "+refs/heads/$branch:refs/remotes/origin/$branch"
    "${G[@]}" merge-base --is-ancestor "$sha" "origin/$branch" \
      || die "the commit $sha is not on origin/$branch after the push"
    log "pushed $sha to $repo $branch as $KIT_GIT_NAME <$KIT_GIT_EMAIL> (verified on the remote branch)"
  fi
  [ "${NO_PR:-0}" = 0 ] || return 0
  if [ "$DRY_RUN" = 1 ]; then
    WRITES=$((WRITES + 1))
    printf 'DRY-RUN: %s pr create --repo %s --base %s --head %s (unless one is open)\n' "$GH" "$repo" "$default" "$branch"
    return 0
  fi
  open=$("$GH" pr list --repo "$repo" --head "$branch" --state open --json url 2>"$BOOT_WORK/err") \
    || die "could not list pull requests of $repo (HTTP $(_status_from "$BOOT_WORK/err"))"
  url=$(printf '%s' "$open" | jq -r '.[0].url // empty')
  if [ -n "$url" ]; then
    skip "pull request already open: $url"
  else
    # The body opens with a TLDR heading: the starter's agent-checks pr-tldr
    # rule fails a pull request whose description does not.
    run_write_stdin "$GH" pr create --repo "$repo" --base "$default" --head "$branch" \
      --title "$title" --body-file - < <(printf '## TLDR\n\n%s\n' "$body")
    url=$(printf '%s\n' "$RUN_OUT" | grep -oE 'https://[^[:space:]]+/pull/[0-9]+' | tail -n 1) || url=""
    did "opened a pull request for $branch in $repo: ${url:-gh printed no URL; gh pr list --repo $repo --head $branch shows it}"
  fi
}

# default_branch_of <clone dir>: the clone's default branch, or die.
default_branch_of() {
  local d
  d=$(git -C "$1" symbolic-ref --short refs/remotes/origin/HEAD 2>/dev/null) \
    || die "the repo has no default branch (empty repo?): run create-repos.sh"
  printf '%s' "${d#origin/}"
}
