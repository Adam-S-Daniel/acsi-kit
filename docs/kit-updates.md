# Getting kit updates by workflow

By default a new kit version reaches you only when you remember to run the
[update block](../README.md#update-your-copy-of-the-kit) and then
`copy-starter.sh` for each repo. This page sets up an optional scheduled
workflow in your own `_agent-guidance` repo that does the reminding and the
copying for you. It never merges anything and never forces a file over one you
changed.

Each Tuesday it:

1. finds the kit's newest release tag and compares it with the version your fleet
   recorded in `.github/kit-version`;
2. when the kit is newer, runs the kit's own `copy-starter.sh --missing-only` for
   each of your fleet repos that exists: one starter pull request per repo
   (branch `starter/<folder>`, reused when open) holding the files the repo
   lacks, plus a `README.md` still exactly as the kit's setup wrote it. A file
   that already exists and differs is never touched. The issue names it, so you
   can merge it by hand, except the files your fleet owns or regenerates
   (`skills.lock`, `.github/workflows/actions.lock`, and the root
   `package-lock.json`, `README.md`, `AGENTS.md`, `repos.yml` and `fleet.yml`),
   which always differ and are only counted. A lockfile deeper in the tree is
   the kit's own, so it is listed;
3. opens one pull request on `kit-update/record` that writes the new version to
   `.github/kit-version`. Merging it means "I have taken this version up";
4. files one issue, labeled `kit-update`, or refreshes the open one, listing each
   repo's result and the steps only you can do: your kit clone, `fleet.env`, the
   Apps and their installations, new secrets, claude.ai routines.

A rerun changes nothing: branches, pull requests and the issue are reused. Once
the record pull request is merged, the next run closes the issue.

## Set it up

You need the `guidance-sync` App from [step 6](quick-start.md), installed on
every fleet repo, and its variable `APP_CLIENT_ID` and secret `APP_PRIVATE_KEY` in
`_agent-guidance`. The workflow mints its token from that App and asks for four
of the permissions it already has (contents, pull requests, issues and
workflows: write). It needs no new App, no personal access token, and no wider
permission. No script can read a GitHub App's permissions for you, so check
them on the App's settings page (Settings, Developer settings, GitHub Apps,
Edit, Permissions): Repository permissions Contents, Issues, Pull requests
and Workflows must each read "Read and write". A `guidance-sync` made before
the kit asked for Workflows lacks it. A missing permission shows up only when
the workflow runs: "Mint the guidance-sync token" fails with "The permissions
requested are not granted to this installation", without naming which. Set it
on the App's settings page, save, and accept the new permission on the App's
installation (Settings, Applications, Configure).

1. Copy [`bootstrap/templates/kit-update.yml`](../bootstrap/templates/kit-update.yml)
   to `.github/workflows/kit-update.yml` in `_agent-guidance`, in a pull request.
2. The repo uses an `actions.lock`, so add the two actions the file uses and
   regenerate it: the lines `'actions/checkout@v7.0.1'` and
   `'actions/create-github-app-token@v3.4.0'` under a new
   `'.github/workflows/kit-update.yml':` key, then `gh actions-lock --no-narrow`.
   The tags in the lockfile must match the ones in the file: if your other
   workflows lock an older tag of either action, change the file's `uses:`
   line to that tag too, or move them all forward together.
3. Set these repository variables on `_agent-guidance` (Settings, Secrets and
   variables, Actions, Variables), each the value of the same key in your
   `fleet.env`: `KIT_PLAN`, `KIT_CLAUDE_PLAN`, `KIT_TIME_ZONE`, and, when you
   set them, `KIT_OWNER_NAME` and `KIT_OWNER_TWO`. The owner is the repo's owner.
   Variables, not secrets: none is sensitive.
4. Run the workflow once from the Actions tab with `dry_run` set to `true`, then
   with it `false`.

The workflow has only a schedule and a manual trigger, so it has no pull
request or push path to filter, and it is not a required check.

## Which version it follows

Release tags only, never the kit's `main`, so you do not take every daily
re-sync. Tags that look like `v1.2.3` (or `1.2.3`) count, newest by version
number.

The kit has published no release tag so far. Until it does, the workflow
follows a commit you choose: set the variable `KIT_PINNED_COMMIT` to a full
40-character commit sha of the kit, and move it when you want a newer kit. With
neither a tag nor a pin, the run reports that and does nothing, and still
succeeds. `KIT_URL` (default [the kit's own repo](https://github.com/Adam-S-Daniel/acsi-kit)) names a fork instead.

## What it cannot do

- Overwrite a file you changed. The workflow copies only files the repo lacks,
  and the issue lists the files that differ (apart from the ones your fleet owns
  or regenerates). Merge them by hand.
- Anything on your computer, or on claude.ai, or in an App's settings. GitHub's
  API does not let a workflow read or change App installations either.
- Merge the pull requests, or turn on auto-merge: GitHub's REST API has no call
  for it, and a token that could merge would be wider than the App's current
  use.
- Rebuild generated files: run `bash bootstrap/regenerate.sh` tasks from your
  clone after merging.

## Cost

A run with nothing new takes under a minute. A run that copies a starter for
`skills-evals` with a `TIME_ZONE` other than `UTC` also runs `npm ci` and
rebuilds the explorer. That has not been measured on a hosted runner; read the
first run's duration against your 2,000 free private-repo minutes a month.
