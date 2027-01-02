# Running it week to week

| When | What happens | What you do |
|---|---|---|
| Every 3 hours to weekly, by plan | The fleet worker | Read its list of pull requests that need you |
| Daily | The roster refresh, fixture supply, the draft lane, retirement verdicts, the changelog watcher (weekly on Pro and Max 5x), the drift report (including its guidance overlap section), memory curation and memory promotion, and on your machine the session miner and usage census | Nothing, unless an issue or pull request is waiting on you |
| Weekly | The eval plan (Tuesdays 07:00 UTC), which runs only what you [asked for](evals-and-loop.md#asking-for-an-eval) or a new model's batch | Skim any results on `persistent/eval-results`, and act on the drift report's guidance overlap section by the rules in `_agent-guidance`'s README, "Repeated guidance across repos" (a check first, then a skill, then `base.md`) |
| Weekly, if you added it | `kit-update.yml` in `_agent-guidance` ([setup](kit-updates.md)) | When it files a `kit-update` issue, work through its list, then merge the record pull request |
| Before you cut or rewrite a skill or guidance section you use | Its evals, once you ask | Add a row to `skills-evals`' `evals/requests.yml` |
| On demand | A `plugin-runtime-review` deployment, a routine prompt change, a leaked key | Only you can do these |
| After any settings change | `bash bootstrap/verify.sh`, and `bash bootstrap/verify.sh --only settings` | Fix what it reports `FAIL` |

## Changing settings

Every repo setting lives in `repo-settings/fleet.yml`. Change it in a pull
request on `repo-settings`. On merge, `repo-settings.yml` applies it to both
owners once you approve the `fleet-apply` deployment (on `PLAN=free` there is
none: run `bash bootstrap/apply-settings.sh` yourself), and a daily drift
check opens an issue if a repo no longer matches. Don't change a ruleset by
hand in the GitHub UI, because the next apply will put it back.

## When a scheduled workflow stops running

In a public repository, GitHub turns a scheduled workflow off after 60 days
with no activity in the repository ("scheduled workflows are automatically
disabled when no repository activity has occurred in 60 days", [GitHub's
docs](https://docs.github.com/en/actions/managing-workflow-runs-and-deployments/managing-workflow-runs/disabling-and-enabling-a-workflow)),
so its scheduled runs just stop, with no failed run and no issue, and to
turn it back on you open the repository's **Actions** tab, click the
workflow in the left sidebar, and click **Enable workflow**.

## When the allowance runs short

If an eval you asked for is held back and the week still has room, raise
`weekly_points` in `skills-evals`' `evals/on-demand.yml` in a pull request,
then lower it after the reset. It can't pass `weekly_cap` in
`evals/budget.yml`. Don't
remove the guard.

## When an eval does not arrive

If the run ends with "the loop reserve is stale", the optional [dashboard
refresh](routines.md#dashboard-refresh) has not run in the last 3 days. Run
it, or [go back to the estimate](evals-and-loop.md#the-budget). "The loop
reserve cannot be read" usually means you added evals with an older kit, whose
`evals/budget.yml` has no `loop_jobs_estimate`: take the newer starter.

Check these in order. Did `routine-eval-fire.yml` start the routine (its run
log says the trigger accepted the request, and a `claude/eval-*` branch
appears)? Did the routine session report a guard refusal? Did
`routine-eval-ingest.yml` reject the branch? A green fire workflow only
means the API accepted the request.

## Rotating a leaked key or bearer

- **An App key:** generate a new private key on the App's settings page and
  store it under the same name, in the same repo and environment
  ([GitHub Apps](settings-and-apps.md#github-apps) lists them), from stdin:
  `gh secret set <NAME> [--env <environment>] --repo <you>/<repo> < key.pem`.
  Delete the download, then delete the old key on the App's page.
  `bash bootstrap/verify.sh --only apps:<app>` checks the names.
- **The eval runner's bearer:** create a new API trigger token on the
  routine's page at https://claude.ai/code/routines, then
  `bash bootstrap/set-secrets.sh --only routine-fire --rotate`.
- **The privacy denylist:** edit the file outside your repos, then
  `bash bootstrap/set-secrets.sh --only privacy --rotate --denylist ~/.config/privacy-denylist.txt`.
