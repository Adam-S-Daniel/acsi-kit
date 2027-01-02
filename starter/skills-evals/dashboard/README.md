# ACSI Dashboard

The private companion of the ACSI Explorer. It keeps only what the public
explorer does not show: what waits on you, what is running, and private use and
cost. Results are in the explorer, and the top bar of every tab links there.
Evals run only when asked for
([`evals/on-demand.yml`](../evals/on-demand.yml)). It is a claude.ai Dashboard
artifact: the page (`page/index.html`) plus named datasets
(`page/datasets.json`). Some datasets load live through the GitHub connector. The
rest are JSON snapshots that `build.py` writes and a refresh session uploads.
Why it is split this way:
[ADR 0022](../docs/decisions/0022-the-private-dashboard-keeps-only-what-the-explorer-does-not-show.md).

## One app, three builds

This page and the ACSI Explorer share one source: `explorer/src` builds
`tool/index.html` (the public page, read from `latest.json`),
`page/index.html` (this page, read from the `explorer` dataset) and
`explorer/dist/artifact/index.html` (the public page as a claude.ai artifact,
below). Never edit `page/index.html` by hand: change `explorer/src`, run
`npm run build` in `explorer/`, and commit every page; `explorer/test/run.js`
and `npm run check` fail when any is stale.

`explorer/dist/artifact/index.html` is the public page for publishing as a
claude.ai artifact with `latest.json` as a file beside it. An artifact's
content security policy is `connect-src 'self' blob:`, so it cannot fetch
`latest.json` from raw.githubusercontent.com; this build reads the relative URL
`latest.json` from its own origin and takes no `?data=` override. It is the
public entry with `src/adapters/artifact.js` in place of `src/adapters/web.js`
(`explorer/build.js` swaps the import), so it shows the same public views and
holds no private code; `explorer/test/run.js` checks that it names no
raw.githubusercontent.com URL, fetches no literal URL and leaks nothing private.

The private page has four tabs and opens on Today.

| Tab | Route | What it shows |
|---|---|---|
| Today | `#/needs` | A headline counting what waits on you (or "Nothing is waiting on you") and that list, one "Needs attention" table (a kind with more than 3 rows folds into one row whose title opens the whole set; every row links to its evidence), task health (problems only), this week's eval allowance, what Claude did on its own, what is coming up, the data times, and a link to the explorer's Changes page |
| Activity | `#/activity` | What Claude did on its own, tasks with their cost, check-ins, the run console, live PRs and issues, saved eval runs, threads. A panel with no data is hidden |
| Private use and cost | `#/private` | Cost and benefit, by week, development spend, "Do eval runs end in a verdict?", use in every repo, why each model is in use, private skills |
| Setup | `#/setup` | Every component of the system in setup order, optional ones marked, with the pieces each needs and whether each is in place (see "The Setup tab") |

A skill marked private also has its own page here (`#/skills/<name>`), with a
"Private" badge. In the use table, the Repos cell of a skill opens to its uses
and last week seen in each repo. Search covers pull requests, issues and private
skills only.

Where `#/needs` or an alert is about a public check, skill or section, or about
what changed, it links to the explorer: `explorer_url` from `config/site.json`
plus the same route (`#skills-<name>` in place of `#/skills/<name>` when the address is on
claude.ai, where an artifact page receives only a plain `#name`). With `explorer_url` `null` there are no such links, and one
line says where to set it. An old address of a page that moved (`#/hooks/<check>`,
`#/skills/<public>`, `#/guidance`, `#/models`, `#/changes`, `#/evolution`,
`#/summary`, `#/method`) shows a short "This moved to the ACSI Explorer" page with
a link to the same page there. `#/spend`, `#impact` and `#costbenefit` open
`#/private`, and the other old tab hashes (`#overview`, `#evals`, ...) and routes
(`#/loop`, `#/impact`, `#/ops`, `#/removed`) still resolve.

The pages use one typeface (Mona Sans) on a white page with a deep green header
band, or near-black green in dark. Green means gained, vermilion lost and gray
without; yellow marks only what waits on the owner.

A snapshot older than 25 hours shows a banner on every tab. The public build says
"the owner" where this page says "you", and folds checks in private repos into one
row. Its bundle never holds private view code, private dataset ids or `dash` (an
AST check in `explorer/test/run.js`), and the private bundle holds none of the
public views.

Each private panel reads its datasets through `explorer/src/private/` and hides
when they are empty, loading or only a placeholder row. `build.py` uploads a cut
copy of the public document as the `explorer` dataset: only what this page reads
(the keep-list is `PAGE_KEEP` and the lists after it). A test checks that the
page draws the same from the cut copy as from the whole document, so a change
that makes the page read a new field adds it there. The optional
`explorer_private` dataset (private-skill results, same schema) merges in.

## The Setup tab

`setup.yml` lists the components, the pieces each needs (a repository, a GitHub App,
a secret, a scheduled task and so on) and how each piece is checked; its opening
comment explains the fields. Add a component or a piece there, never in the page. Names
match the ACSI Kit's own lists (`bootstrap/lib/common.sh`), and each component links
to the kit page that says how to set it up. Scheduled tasks in your
`config/routines.json` that no component names show under "Your other scheduled tasks".

The tab says what is set up, and a part can be set up while its work is switched off.
So a component whose work depends on the eval mode (`evals/on-demand.yml`) has one
`what` per mode in `setup.yml`, and a task that works in one mode only carries
`only_in_mode` in `config/routines.json`, which adds a line saying it stops at once.

`refresh/setup_probe.py` reads GitHub, and `setup_status.py` turns its answers, your
scheduled tasks and the usage counts into one row per component. What could not be read
says "can't tell" and never "missing". A cloud session may not list secrets, variables
or environments, so there a workflow step that needs them and passed is the proof. For
the rest, run the probe on your own computer, where `gh` is signed in as you, after setup and
whenever you add or change one:

```bash
python3 dashboard/refresh/setup_probe.py --out setup.json
```

Then give `setup.json` to a session that has the dashboard folder, to run
`python3 -I dashboard/refresh/setup_probe.py --merge setup.json`. The file holds names and
dates, never a value. An answer counts for `READING_DAYS` (`setup_status.py`), then the
piece says "can't tell" until it is read again.

## Layout

| Path | What it is |
|---|---|
| `build.py` | Builds every snapshot dataset from the results branch, `evals/budget.yml`, `evals/roster.yml`, the input dumps and the config |
| `setup.yml`, `setup_status.py` | The system's components and their pieces, and the rules that judge each piece (the `setup` dataset) |
| `page/index.html` | The page, generated from `explorer/src` (see above) |
| `page/datasets.json` | Every dataset's title, description and source. Live ones are GitHub connector queries; snapshot ones are `file` sources that point at an uploaded blob. The queries and sentences that name repositories are written by `explorer/build.js` from `issue_repos` in `explorer/display.json`: edit that file and run `npm run build` in `explorer/`, never the entries by hand |
| `../explorer/display.json` | The two display settings every page reads: `time_zone` (IANA name, for example `Europe/Berlin`) and `issue_repos` (`["owner/repo", ...]`, the repositories whose issues, open pull requests and merges the dashboard lists; the first holds the data). The build fails naming the file and key when one is missing or invalid |
| `config.example/` | The owner's own lists, in invented data. Keep the real copy outside this public repo |
| `inputs.example/` | The read dumps a refresh collects, in invented data |
| `smoke/` | Renders the page with a mocked runtime and fails on any page error |
| `refresh/` | The refresh helpers (see Refresh); every one reads and writes only under `DASHBOARD_HOME` |
| `tasks/` | The prompt for the scheduled task that keeps the page current |

## Refresh

The refresh is a procedure in this file plus the helpers in `refresh/`; the
owner's data stays outside this public repo, in one private folder named by
`DASHBOARD_HOME` (`config/`, `inputs/`, `ds/` and `watch/`). Every helper stops
when `DASHBOARD_HOME` is unset. `tasks/refresh.md` is the scheduled-task prompt:
it names only this file, the private folder and the dashboard's URL, so a change
to the procedure is a pull request here, never an edit to the task.

### Every run, in order

**Main session (the scheduled task's own thread): stop reading here and follow
`tasks/refresh.md` "Run".** It starts the subagents that do the steps below; you do none of
them yourself. The task's stored prompt still points at this section, and agents cannot edit
a project task's prompt (2026-11-18), so this line is the entry point.

**Who runs what.** The main session only dispatches, as `tasks/refresh.md` "Run" says: it
runs on Opus whatever the task page says, and each of its calls re-reads a context that starts
near 100k tokens. Steps 1 and 3, step 2, and steps 5 (with its fire cost ledger), 5a and 5b run in three
subagents at once (Haiku for steps 1 to 3, Sonnet for steps 5 to 5b); their tool output is large (every thread, the owner's new messages,
every session and every scheduled task). Each writes its result straight to the file or helper
the step names (step 5 also writes arg 1 to `$REFRESH_WORK/arg1.json` and the run list for
step 6 to `$REFRESH_WORK/runs.json`) and returns one line: its counts, or the `STOP:` text.
Steps 0, 4 and 6 to 12 run after them in one Sonnet subagent, which reads those files
(`"$(cat "$REFRESH_WORK/arg1.json")"` as arg 1) and handles every `STOP:` itself. Why: on
2026-11-15 a run that made the listing calls itself grew to 324k tokens and cost $5.43, and on
2026-11-18 a run that kept steps 0, 4 and 6 to 12 in the Opus session made 47 Opus calls.

0. **Setup.** In a skills-evals checkout run `git fetch origin main && git checkout --detach origin/main`
   before anything else (helpers are read from that commit; `refresh.sh` never checks out),
   and `export DASHBOARD_HOME=<private folder>`; run every later step from the checkout's root.
   The session needs these repos attached (add_repo, push access for the gh API): skills-evals,
   acsi-agentskills-private when `page/datasets.json` defines `explorer_private` (cloned beside
   skills-evals, or at `AGENTSKILLS_PRIVATE`), and every repo named in `site.json`
   `run_console_repos`, `loop_pr_repos`, `environment_review_repos` and `extra_workflows`, and every
   repo `setup.yml` names (one that is not attached keeps its last answers on the Setup tab).
1. **Threads.** Note the current time, call `list_threads` with no `since` or `state` filter and
   follow `next_cursor` through every page, then run
   `python3 -I dashboard/refresh/threads_from_transcripts.py --since <the time you noted>`. It reads
   those results from the session's transcripts and rebuilds `inputs/threads.json` (never a patch
   when the session has transcripts: `thread_id`,
   `title`, `state`, `last_activity_at`, `resolved`, `session_id`), and stops
   when a page is missing. Never retype the full listing.

   **No transcripts.** Some containers save no session transcripts (first seen 2026-12-23, when
   that run stopped here). Check before paging: when
   `grep -rl --include='*.jsonl' '"tool_use"' ~/.claude/projects` prints nothing (such a session can
   still hold a one-line file with no tool calls), do this instead, and do not look for transcripts anywhere else:
   - `python3 -I dashboard/refresh/threads_from_transcripts.py --window` prints a time. Call
     `list_threads` with `since` set to it and `limit: 100`, every page, and note its `total`.
     It returns every thread active or resolved after that time, so rows it leaves out are unchanged.
   - Two workers do this separately, at the same time, neither seeing the other's file: make that
     call and write its rows, all of them and only them, as a JSON list with the six fields above,
     each value copied from the answer (`resolved` is `null` when the row has none), one to
     `$REFRESH_WORK/threads_changed_1.json`, the other to `threads_changed_2.json`.
   - Call `list_threads` with `limit: 1` and no filter for the full listing's `total`, then run
     `python3 -I dashboard/refresh/threads_from_transcripts.py --changed "$REFRESH_WORK/threads_changed_1.json" "$REFRESH_WORK/threads_changed_2.json" --listed <the first total> --total <the second>`,
     with `--partial` at the end when that unfiltered answer has `"complete": false`: its `total` then
     leaves out the threads started longest ago, so the helper takes it as a floor and keeps the stored rows.
     It writes nothing unless both counts match and the two copies are identical (a working
     thread's activity time may differ by up to 10 minutes). When they differ, or a thread
     started between the calls, both workers copy again; never edit one copy to match the other.
   For each new thread, `get_session` it and add its branch suffix to `inputs/thread_branches.json`.
2. **Owner messages (ledger).** Read `inputs/owner_messages_read.json` `read_through` and
   `chat_cursor`. Note the current time, then:
   - `read_project_chat` pages oldest first. Start from `cursor: <chat_cursor>` when it is set
     (a refused cursor means start with none) and follow `cursor` until `has_more` is false.
     Keep the cursor that fetched the LAST page (the saved one when only one page came back).
     Without it, every run paged the whole chat, 20 pages and about 370k characters on
     2026-11-18, to find six new messages.
   - `read_thread` every thread active since `read_through` (`list_threads since`), with
     `order: "newest_first"`, `limit: 20`, stopping once a page reaches messages older than
     `read_through`.

   Pass the owner's own messages, ids and times only, and the time you noted at the START
   (never the old `read_through`, even when nothing new came back), to
   `python3 -I dashboard/refresh/append_owner_messages.py --read-through <the time you noted> --chat-cursor <the cursor you kept> '<json>'`
   (or `@file`). It skips ids already present and keeps the saved cursor when `--chat-cursor` is left out.
3. **Session costs (ledger).** For every thread session active since the last refresh,
   `get_session` (its id with the `session_` prefix: `list_threads` gives `cse_`, and the
   2026-11-18 run lost 19 of 26 calls to errors) and append with `python3 -I dashboard/refresh/append_session_costs.py '<json list>'`
   (fields in that script; `cost_usd` is `external_metadata.usage.cost_usd`, a 404 is error `not_found`).
4. **Loop PRs.** `bash dashboard/refresh/loop_prs.sh`.
5. **Scheduled tasks.** `list_triggers` (every page; it pages early by size) plus `get_trigger`
   for every on-demand task in `config/routines.json` (empty `source.cron`). Build arg 1:
   `{id: {enabled, cron_expression, next_run_at, last_run, created_at}}` for every non-retired
   trigger row. For each trigger row whose config has `repos`, read the task's last run with
   `get_session` and add `attached_repos` (the `owner/name` of each `session_context.sources`
   repository, names only) to that trigger's entry in arg 1; leave the key out when there is no last
   run. `build.py` then flags a row whose attached list differs from `repos`. `refresh.sh` fills a row's missing `added` date from `created_at`. Also refresh
   `inputs/trigger_list.json` (one-shot tasks; drop ones that have run).
   - **Fire cost ledger.** The ledger is `spend/routine-fires.jsonl` on the private
     `persistent/usage-events` branch of `example-adopter/acsi-agentskills-private` (attach it
     with `add_repo`, push access): it names private tasks and session ids, so it never goes in
     this public repository. Shallow-clone that branch (`git clone --depth 1 --branch
     persistent/usage-events ...`) and export `ROUTINE_FIRES_LEDGER=<clone>/spend/routine-fires.jsonl`.
     Also sparse-clone `.github/workflows` of `example-adopter/_agent-guidance` to
     `<root>/_agent-guidance/.github/workflows` (`git clone --depth 1 --filter=blob:none --sparse`,
     then `git sparse-checkout set .github/workflows`) and export `WORKFLOWS_ROOT=<root>`: the fleet
     worker's runs a week come from the workflow that fires it. `refresh.sh` stops when either is
     missing, since scheduled-task cost would read as no value.
     For each of the rows above whose `last_run.session_id` is not yet in the ledger and whose
     `last_run.finished_at` is set, read the session's final
     cost: `list_events` with `kinds: ["result"]`, `limit: 100`, no cursor, and take
     `total_cost_usd` from the newest result; also `get_session` (`session_` prefix) for
     `external_metadata.usage.cost_usd` and `last_served_model`. Append with
     `python3 -I dashboard/refresh/append_routine_fires.py '<json list of {trigger_id, name, fired_at, finished_at, status, session_id, total_cost_usd, session_usage_cost_usd, last_served_model}>'`;
     it skips session ids already present. When it appended any, commit only that file
     (noreply identity, message `spend: routine fires`) and push with
     `bash scripts/push_with_rebase_retry.sh origin persistent/usage-events` from the clone.
     Only `last_run` is visible, so a task that fires more than once between refreshes loses
     the fires in between. acsi-kit's plan model and `scripts/automatic_spend.py` read this ledger.
5a. **Run watch.** A failed scheduled run reached nobody: the Fleet worker's session fired 2026-12-20
   00:22 UTC died 210 s in ("Autocompact is thrashing"), the task record showed it failed (status
   FAILED, failure_reason RUN_ERRORED), nothing read that record, and the fire workflow stayed green
   because it only checks that the fire request returned HTTP 200 (it holds no token that can read
   sessions, by the owner's choice). So this step writes one record per scheduled task to
   `inputs/run_watch.json` and runs `python3 -I dashboard/refresh/run_watch.py`, which judges them.

   **The registry is `config/routines.json`, and the helper reads it itself.** Never copy a name, a
   cadence or `expect_every_hours` from it into a record, and never use its rows as the list of
   tasks to write. The first real run (2026-12-20) wrote a record only for the eleven tasks that had
   a row; the Loop worker, Memory promotion and Handoff measurements had no row and went unwatched,
   and nothing said so. So the helper compares the two both ways: a row that is not `retired` and
   whose `source.kind` is `trigger`, with no record, is `unwatched-task`; an enabled task with a
   record and no such row is `unregistered-task`, and its runs are checked all the same.

   **Which tasks get a record.** Every scheduled task step 5 read, whether or not it has a row and
   whether or not it is enabled:
   - every row `list_triggers` returned, on every page, except a one-off check-in: a row whose
     `run_once_at` is set or whose `created_kind` is `reminder` (the account lists dozens; they go to
     `inputs/trigger_list.json` as step 5 says and get no record). When you cannot tell, write the
     record and copy the row's `run_once_at` and `created_kind` into it: the helper leaves a one-off
     with no row alone.
   - every task step 5 read with `get_trigger`.
   - every enabled, recurring task of the whole account whose prompt names an `example-adopter`
     repository. `list_triggers` shows only this project's tasks unless you pass
     `all_in_account: true`, so make that call too (`recurring: true`, `enabled: true`). Leave out
     the account's other tasks: they are not this system's.

   **The file** is `{"checked_at": "<the UTC time you noted at the start of this step>", "tasks": [<records>]}`.
   **A record** has these keys, each value copied from the tool's answer as read, never retyped
   from memory (the task's row in `list_triggers`, or the `trigger` object of `get_trigger`'s answer):
   - `trigger_id`, `name`, `enabled`: the task's id, its `name` and its `enabled`.
   - `cron_expression`: the task's `cron_expression` exactly as read, with any `CRON_TZ=` prefix;
     `""` when it is empty (a task fired on demand has none).
   - `last_run`: the task's `last_run` object whole (`status`, `status_bucket`, `failure_reason`,
     `fired_at`, `finished_at`, `session_id`), or `null` when the task has none. With `null`, or
     with no `session_id`, leave the next three keys out.
   - `autocompact_state`: call `get_session` on `last_run.session_id` (with the `session_` prefix in
     place of `cse_`, as in step 3) and copy the object under the key `autocompact_state` whole,
     wherever in the answer that key sits, with every key it has (`threshold`, `effective_window`
     and the rest). `null` when the answer has no such key or the call fails. Do not work a number
     out of it: the helper takes the compact point from `threshold`, else 0.8 x `effective_window`.
   - `start_context_tokens`: the size of the session's FIRST model request, from `list_events` on
     that session with `kinds: ["assistant"]` (leave `kinds` out if the tool refuses that kind). The
     first request is the OLDEST event that carries a `usage` object (it sits in the event's
     `message`); write the sum of its `input_tokens`, `cache_read_input_tokens` and
     `cache_creation_input_tokens`. If the tool's schema has an argument that returns the oldest
     events first, use it with `limit: 5`. Otherwise the newest events come first: call it with
     `limit: 100` and follow its cursor to older pages until a page returns no further cursor, at
     most 3 calls for one session; only that last page holds the first request. Write `null` when 3
     calls do not reach the last page, when no event carries `usage`, or when the call fails. Never
     write a later request's usage: every later request is larger, so it would read as a start near
     the compact point.
   - `context_note`: only when `autocompact_state` or `start_context_tokens` is `null`: what the tool
     answered, in under 15 words and with no ids, for example `get_session: no autocompact_state
     key`, `get_session: HTTP 404`, `list_events: first request not reached in 3 calls`,
     `list_events: no usage on any event`.
   - A run whose `finished_at` is under 5 seconds after its `fired_at` only started a project
     thread (this refresh's own task does): its session is a stub with no model request. Make no
     session call for it; write `autocompact_state` and `start_context_tokens` `null` and
     `context_note` `stub session: the task starts a project thread`.

   Do not write `expect_every_hours`, `compact_point_tokens` or `auto_compact_window` (the helper
   ignores the first and reads the other two only when a record gives them), nor `recent_runs`
   unless you already hold a task's earlier runs (`status`, `fired_at`, `finished_at` each): a task
   record shows only its last run, so the helper takes earlier runs from `inputs/run_stream.json`
   (step 6 of earlier refreshes), and `run-short` stays silent until that holds five completed runs
   of the task. A reading you could not take is a `null` and a note, never a guess: the helper
   reports a missing reading as its own finding and never as a pass.

   **Cadence** is the helper's to work out, in this order: the row's `expect_every_hours`; else the
   longest wait between two fires of the task's cron (the record's `cron_expression`, else the
   row's `source.cron`); else none. A task with an empty cron and no `expect_every_hours` is fired
   on demand: nothing says when its next run is due, so it gets no `no-recent-completion` check,
   only the failed-run and context checks. That is how the Loop worker is handled without its name
   appearing in code: its fire workflow holds every fire while the account is ahead of its weekly
   pace, so it goes days without a run on purpose, and its row carries no `expect_every_hours`
   (step 10 keeps it that way).

   **A run stopped on purpose** reads as failed or abandoned, and would be sent again every week
   until the task runs again. Record it in `$DASHBOARD_HOME/config/cancelled_runs.json` (optional;
   shape in `config.example/`), a list with one entry per run:
   `{"trigger_id": "<the task>", "session_id": "<that run's last_run.session_id>", "fired_at":
   "<that run's last_run.fired_at>", "reason": "<why it was stopped>", "link": "<https link to the
   evidence>"}`. Copy the session id and the fire time from `inputs/run_watch.json`; the session
   id's `cse_` and `session_` forms both match. The fire time is required because a task may reuse
   one session for every run, so the two ids alone would also hide its later failures. Add an entry
   only when there is evidence that someone stopped that run, never because its status is
   `ABANDONED`: a run nobody cancelled can end that way too. The entry leaves out `run-failed` for
   that one run; a later failed run of the task, and every other task, is still reported. It adds no
   `no-recent-completion` line in place of the one it leaves out until the stopped run is itself
   over twice the cadence old; a task whose last completed run is that old is still reported.

   With `RUN-WATCH: <n>` above 0 (n is the number of lines to send) the main session sends
   `$REFRESH_WORK/run_watch.txt` to the coordinator and runs `run_watch.py --mark`
   (`dashboard/tasks/refresh.md`, step 6). Findings:
   - `unwatched-task` and `unregistered-task`: the registry and the input disagree, as above. This
     step never adds or changes a row; the line goes to the coordinator like any other.
   - `run-failed`: the last run's status, bucket or failure reason says it failed.
   - `bad-cancelled-run`: an entry of `config/cancelled_runs.json` lacks a `trigger_id`,
     `session_id`, `fired_at`, `reason` or https `link`, or the file does not parse. It is ignored, so the failed
     run it meant to record is still reported.
   - `run-short`: a run with no error status that ended under half the task's own shortest earlier
     completed run, so a task whose runs often end quickly does not report each one; a heuristic.
   - `context-over` and `context-near`: the run started above its compact point, or within 15% of it.
   - `no-recent-completion`: no completed run for twice the cadence, the build's "Late" rule; a run
     still in flight counts only once it has been in flight that long. While such a run is within
     that time, an older completion is not reported when the newest earlier run on record
     completed and was fired in the last 48 h: the history holds one reading a day, not every run.
   - `unknown-context`: up to two lines, each naming its tasks: one for tasks whose last run's start
     size was not read, one for tasks with a start size and no compact point (with that size, what
     the record showed in its place, and your `context_note`). On 2026-12-20 four of eleven tasks
     had a start size and seven a compact point, so expect this line: a session's record does not
     always show the state, and a long session's first request is pages back.
   - `unknown-cadence`: a task with no `expect_every_hours` and a cron that is missing from both
     the record and the row, or does not parse.
   - `unreadable-record`: a record that does not have the shape above; it was not checked.
   - `unreadable-registry` and `unreadable-input`: `config/routines.json` or the input file is
     missing or does not parse (or one row of the registry does not). The helper reports it, still
     checks what it can, exits 0 and never prints `STOP:`, so this step cannot hold up the refresh.

   Each finding is sent once and a standing one again after 7 days, counted per task, so a task
   that newly joins a line is sent at once. Never switch a task off or edit it because of a finding.
5b. **File storage.** The artifact keeps every uploaded file, and nothing read how full it was until
   it was 83% full on 2026-12-31 (skills-evals#1617). Call `list_assets` on the dashboard with
   `limit: 1` and pass the answer's `usage` object:
   `python3 -I dashboard/refresh/store_usage.py '<usage, json>'`. It appends the reading to
   `inputs/store_usage.jsonl` and prints `STORE: <0 or 1>`; put that in the run's result line. With
   1, the main session sends `$REFRESH_WORK/store_usage.txt` to the coordinator and runs
   `store_usage.py --mark` (`dashboard/tasks/refresh.md`, step 6), and the build lists the same
   sentence under "Waiting on you". When it warns is set in `scripts/store_space.py`; a last
   reading more than two refreshes old is a warning too, so a skipped step shows.
6. **Run console.** `python3 -I dashboard/refresh/collect_runs.py '<list of {trigger_id,name,fired_at,finished_at,status}>'`.
   It keeps 7 days of workflow runs from `site.json` `run_console_repos` (with each workflow's
   own name) and of scheduled-task runs in `inputs/run_stream.json`. The build keeps only the
   ACSI loop's runs (`scripts/loop_activity.py`).
7. **Build.** `bash dashboard/refresh/refresh.sh '<arg 1>' '{}'`, with `ROUTINE_FIRES_LEDGER` and
   `WORKFLOWS_ROOT` exported from step 5 (it stops without them). It runs `half_built.sh`, reads
   workflow runs and states, builds every dataset into `$REFRESH_WORK/ds_now` (default
   `/tmp/dashboard-refresh/ds_now`) and lists what changed.
   - A line starting `STOP:` means an input is missing or stale. Do what it says and run it
     again. Never edit a dataset or input by hand to get past it.
   - A line starting `MISSED:` means an earlier scheduled run never happened. Put that in this
     run's log line.

   `refresh.sh` also runs `refresh/copy_standing_yes.py`, which copies the standing-yes log
   (the file at `site.json` `standing_yes_log`, read only) to `inputs/standing_yes.md`. A missing
   key or an unreadable log prints a `SKIP:` line, removes the old copy and does not stop the run;
   the page's "What Claude did on its own, last 7 days" panel (Activity tab) then reads "Log not found". Put that line in the
   run's log when it prints.

   It also runs `refresh/setup_probe.py` for the Setup tab, which prints `SETUP: <n> of <m> answered,
   <k> refused this time`. Refusals are normal (secrets, variables and environments); a `SKIP:` line
   goes in the run's log.

   After `refresh.sh`, run `python3 -I dashboard/refresh/stale_alarms.py` and put its
   `ESCALATE: <n>` in the run's result line. It reads `inputs/half_built_issues.json` for alarms
   that are unworked: open, labeled `agent-ready`, with none of `agent-working`, `agent-blocked`,
   `needs-owner` or `on-hold`, and either the queue-stall alarm itself (`Cross-check failed:
   agent-ready-issue-unworked`) or 3 or more days old at the file's `checked_at`. An open issue
   labeled `needs-thread` counts from its first day: the weekly fleet health audit uses it for
   findings no worker takes, and that audit cannot reach the coordinator itself. The others sit
   in the Fleet worker's own queue, so when that queue stalls nobody reads them (2026-12-09 to
   2026-12-11). With n above 0 it writes the coordinator's message to `$REFRESH_WORK/escalate.txt`;
   the main session sends it, then runs `stale_alarms.py --mark`, which records the alarms in
   `watch/escalated_alarms.json` so each is sent again only after 7 days.

   Build details: `build.py` needs PyYAML and imports `scripts/allowance_guard.py` and
   `scripts/eval_facts.py`. When `page/datasets.json` defines `explorer_private`, `refresh.sh`
   copies `explorer/private.json` from acsi-agentskills-private's `persistent/eval-results`
   branch on every run, and stops if that repo cannot be read. Nothing in the kit writes that file,
   so a repo without it is skipped and the page shows no private skill results.
   `build.py` copies `explorer/latest.json` unchanged into the `explorer` dataset and refuses to
   build without it. `refresh.sh` then runs `pack_datasets.py`, which compresses the four big
   datasets in `ds_now` (13 MB a day became about 1 MB); the page's loader unpacks them. Upload them
   as they are in `ds_now`, and never upload `explorer.json` straight from the results branch: pack
   it first. It refuses to write an empty dataset: an empty list reads as "failed to
   load" on the page, so empty lists get one placeholder row (key field `none`), which the page hides.
8. **Compare and publish.** Upload only datasets that changed. Still set `updated` on every `file` dataset the build wrote, changed or not, `budget`, `roster` and `explorer_private` included (each is read fresh every run). The dashboard header's "Updated <age>" is the OLDEST `updated.at` of all file datasets, so one dataset left unstamped makes the whole page read days old (2026-11-13: `budget`, last stamped Nov 9, made it say "Updated 4 days ago" after a run that morning). Every dataset goes stale after 50 hours (two refresh intervals plus two). Skip `eval_allowance` when
   only its timestamps and pace moved. Never skip `refresh`: it changes every run, and the page's
   "refresh did not land" banner reads it.
   For each changed file, run Artifact `publish` with the dashboard's `url`, `asset: true` and
   `file_path`, one file per call. Then run
   `python3 -I dashboard/refresh/dataset_docs.py --out <folder> --at <now, UTC> '{"<id>": "/_blob/<id>", ...}'`
   with the uploaded files' urls. Add `--without explorer_private` at the end when `refresh.sh` printed a
   `SKIP:` line for it: the dashboard has no such document, and one update to a missing document fails them
   all. The first time `refresh.sh` does write that file, `set` `datasets/explorer_private` to its whole entry
   in `page/datasets.json`. The helper writes one update per `file` dataset, uploaded or not, with
   its title, description, schedule and freshness limit from `page/datasets.json`. Send them all as
   `update` writes on `datasets/<id>` in one call (ArtifactData `batch`, or `db_write_files` with
   each file's path), never typing the fields yourself, pinned with `if_version` (read the versions with ArtifactData `list` on
   collection `datasets` only; never list `files`, whose `index.html` doc carries the whole page,
   254k characters on 2026-11-19, which every later call then re-reads). Delete any
   `datasets/<id>` doc that `page/datasets.json` no longer names.
   On `PAGE-CHANGED`, build the page in `explorer/` (`npm ci && npm run build`), smoke-test it with
   `python3 dashboard/smoke/mk.py dashboard/page/index.html <ds> <work> && node dashboard/smoke/run.js <work>`
   (`<work>` is any empty directory; it exits non-zero on any page error), then write it to
   ArtifactData `files/index.html` (field `text`) with `if_version`; keep the `dash/look` doc.
   Then `bash dashboard/refresh/mark_published.sh` (add `page` if you wrote the page): it copies
   what is now live into `$DASHBOARD_HOME/ds`, the baseline the next run compares against.

   **The explorer, when it is a claude.ai artifact.** Do this only when `explorer_url` in
   `config/site.json` starts with `https://claude.ai/`. Any other address is a website that
   updates itself, and `null` means there is no explorer yet: do nothing in both cases.
   On every run, republish that same artifact with this run's results as its `latest.json`
   (`$REFRESH_WORK/er_now/explorer/latest.json`). Also send
   `explorer/dist/artifact/index.html` as its `index.html` when `sha256sum` of it differs from
   `$DASHBOARD_HOME/watch/explorer_page.sha256`, and write the new hash there after the publish
   succeeds. Use `publish_files` with `slug` set to the artifact in `explorer_url` and
   `base_version` from `get_artifact` (or Artifact `publish` with files on that `url`), with
   only the files above. Never create a second artifact: if the publish is refused or the
   artifact is gone, say so in the run's log line and stop this part.
9. **Spend.** Keep `ROUTINE_FIRES_LEDGER` and `WORKFLOWS_ROOT` exported from step 5, and build
   with `--spend` (below) plus `--workflows-root "$WORKFLOWS_ROOT"`: the spend file's
   `loop_jobs` (the loop's automatic jobs' weekly meter use) needs both, and
   `scripts/allowance_guard.py` refuses every fire once it is missing or over 3 days old (a
   budget with `loop_jobs_estimate` reserves that estimate instead, or the old figure if larger). When the
   weeks or `loop_jobs` changed, push only
   `spend/weekly.json` from a detached worktree at origin/main to
   `claude/spend-<YYYYMMDDTHHMMSSZ>` (noreply identity); check the "Ingest routine eval results"
   run is green.
10. **Routine rows.** Reread each row's `schedule` and `note` in `config/routines.json` against
    what step 5 and `inputs/workflow_runs.json` show, and rewrite any sentence that is no longer
    true. A task fired by a workflow on a cadence variable (a repository variable the fire job
    prints): runs whose log says "skipped" did not fire it, and `expect_every_hours` must equal
    that cadence (not for a task its fire job can hold back on purpose: see the end of this
    step). Read the cadence only from the fire job's log, where a skipped scheduled run
    prints `skipped: <VARIABLE> is <N> and the cron line ...`; never from the Actions variables
    API, which answers HTTP 403 to this task (2026-12-14, `FLEET_WORKER_EVERY_HOURS`). Scheduled
    runs over the last day with no such line fired at every slot, so the cadence is the cron's.
    If the logs cannot be read either, leave the row as it is and say which row and why in step
    11's log line and in the run's final message: a row this step could not check is never left
    silently.
    A task whose fire workflow can hold its fires back on purpose is the exception: the Loop
    worker's fire job skips every fire while the account is ahead of its weekly pace, and its log
    then prints `skipped: the account is ahead of its weekly pace`. Such a row keeps `source.cron`
    `""` and gets NO `expect_every_hours`, whatever its cadence variable says: a held task is not
    late, and with no `expect_every_hours` the run watch (step 5a) checks its failed runs and its
    context and nothing else. Never add the key to such a row, and say in step 11's log line when
    you removed one.
11. **Log.** Append one line to `$DASHBOARD_HOME/watch/log.md`:
    `- <UTC start> <UTC end> refresh: <counts, what changed>`.
12. **No backstop wake.** Do not `send_later` to this session. The task starts a fresh thread
    each run, and a wake into a finished run's thread reloads its whole context (300k tokens or
    more) just to read one log line. A run that never happens is caught by the next one, whose
    build prints `MISSED:` (step 7); that run says so in its log line and in its thread.

### When the file store fills up

`list_assets` gives the limits (1 GB and 5,000 files on 2026-12-31). Deleting a file cannot be
undone, so each cleanup needs the owner's yes. A file may go only when all of these hold:

- No `datasets/*` or `files/*` document names its id, and no document in `version-docs` does. Those
  are the dashboard's saved versions: each one in `versions` points at them by hash, and opening it
  reads the files they name.
- Its content exists elsewhere. Old `explorer` files are copies of `explorer/latest.json` in the
  history of `persistent/eval-results`, either as it is there or written again with
  `json.dumps(..., indent=1)`; compare the sha256 `list_assets` gives.

### Standing rules

- Fix the automation, not the data. A wrong number on the page means a step or check is
  missing; add it here or in `refresh/`, then rerun.
- Reply in the owner thread only when something needs the owner; otherwise update the checklist.
- Other sessions do not edit `DASHBOARD_HOME`; they send changes to the session that owns the
  refresh, or open a pull request here.
- Page wording: "git hook" or "Claude Code hook", never bare "hook"; "you", never the owner's
  name. Times show in the zone set by `time_zone` in `explorer/display.json`.
- Config edits go in `$DASHBOARD_HOME/config/`, never in build code. `explorer_private.json`
  goes only to the private artifact, never to `ds/` or anything public.

### Inputs

Each dump lives in `$DASHBOARD_HOME/inputs/` (shapes in `inputs.example/`):

| File | Source |
|---|---|
| `threads.json` | `list_threads` (all pages), its `sessions` entries: `thread_id`, `title`, `state`, `last_activity_at`, `resolved` |
| `triggers.json` | Written by `refresh/refresh.sh` from its first argument (step 5) |
| `trigger_list.json` | `list_triggers` with `recurring: false`, `enabled: true` (all pages): `id`, `name`, `run_once_at`, `enabled`, `hearth_channel_id` |
| `workflow_runs.json` | Written by `refresh/refresh.sh`: the latest runs of every `source.kind: workflow` routine plus `site.json` `extra_workflows`, keyed `owner/repo:workflow.yml` |
| `workflow_states.json` | Written by `refresh/refresh.sh` for the same workflows: each one's `state`. A workflow that is not `active` shows as Paused; a missing file reads as active |
| `needs_owner.json` | `search_issues` with `label:needs-owner is:open user:<owner>`, for each owner in `site.json` `github_owners`: `title`, `html_url`, `repository_url`, `state`, `created_at`, `labels` |
| `waiting_reviews.json` | `actions_list` `list_workflow_runs` with `status: waiting` in each `environment_review_repos` repo: `repo`, `name` (the display title), `environment`, `head_sha`, `created_at`, and `job_url`, the waiting job's page (`list_workflow_jobs`) |
| `open_pr_heads.json` | Written by `refresh/refresh.sh`: open PRs' head shas in each `environment_review_repos` repo |
| `link_states.json` | Optional. `{url: "open" \| "closed" \| "merged"}` for each `waiting_manual` link |
| `session_costs.jsonl` | One line appended per thread session on every refresh, from `get_session` on every thread session active since the last refresh: `v`, `at` (when sampled), `source` (`backfill` or `refresh`), `thread_id`, `session_id`, `created_at`, `updated_at`, `cost_usd` (the session's cumulative API-equivalent dollars, `ccr.external_metadata.usage.cost_usd`), `output_tokens`, `error` (`null` or `not_found`) |
| `owner_messages.jsonl` | One line per message the owner wrote in the project, from `read_project_chat` and `read_thread` on threads active since the last refresh: `v`, `message_id`, `sent_at`, `thread_id`. The owner's own messages only, ids and times only, never text |
| `loop_prs.json` | Written by `refresh/loop_prs.sh`: pull requests in `site.json` `loop_pr_repos` whose head branch starts with a loop prefix (`eval-improve/`, `draft-skill/`, `retire-skill/`, `eval-guidance-improve/`, `retire-guidance/`) |
| `store_usage.jsonl` | Optional. One line per refresh, appended by `refresh/store_usage.py` (step 5b): `at`, `files`, `bytes`, `max_files`, `max_bytes` of the dashboard's file store |
| `standing_yes.md` | Written by `refresh/copy_standing_yes.py`: a copy of the standing-yes log, the file `site.json` `standing_yes_log` names (a markdown table of `date \| thread \| what was done \| link` rows, the outer pipes optional, dates in UTC). The build keeps the last 7 days, newest first. Missing reads as "Log not found" |

`session_costs.jsonl`, `owner_messages.jsonl` and the routine fire ledger are ledgers,
not dumps: append, never rewrite. A missing optional dump builds as empty. Never paste a
credential into a dump.

## Cost and benefit

`build.py` writes two datasets for the cost panel on the private page's "Private use and cost" tab and the explorer's Cost tab. A week runs Monday
17:00 UTC to the next Monday and is labeled by its start date; the first is
`cost_start` in `evals/account-week.yml` (read through `harness/account_week.py`).

- `cost_benefit_weeks`: per week, plan eval runs (`run_count`, `run_points_est` from their
  dollars at the eval rate, and `run_meter_points`, the meter's own movement during skill eval
  runs, kept for reference and never shown: whole-point ticks of the whole account, never
  recorded for guidance eval runs), API-billed eval dollars (`api_usd`,
  from `results/` summaries whose `usage.reasons.meter` is the harness's "API-billed run"
  text), scheduled-task points (`sched_points`, below), the allowance total (`total_points`,
  eval runs plus scheduled tasks, null while `sched_points` is; API credit never joins it),
  development (`dev_usd`, `dev_points`, `dev_estimated`: project threads, kept out of every
  system figure), loop changes merged, real-work reach and owner messages. `verdicts` is the
  current count of decided skill and guidance verdicts, on the latest week only.
- `cost_benefit_summary`: what ACSI used per verdict (allowance points, API
  credit dollars), scheduled tasks a week, decision yield, real-work reach, the Dec 15 bars
  (`bar_changes`, `bar_build`, and `bar_verdict` from Dec 16) and the display rates
  (`eval_usd_per_point`, `sched_usd_per_point`, `thread_usd_per_point`). Each row has a
  `group`: `system`, or `development` for `dev_points`, `bar_build` and
  `thread_usd_per_point`, which the page shows in its own Development panel.
- `routines` rows for scheduled tasks also carry `runs_per_week`, `points_per_run`,
  `points_per_week`, `in_loop` and `lane` (`eval_cap` for the eval runner, whose spend is in eval
  runs), most expensive first; a task with no recorded run on its current model reads null.

With `--spend <file>`, `build.py` also writes the weeks' totals in the shape of
`spend/weekly.json` (`spend_file` in `explorer/schema.json`): per week `eval_runs`,
`plan_meter_points`, `run_usd`, `scheduled_usd`, `api_usd` and `thread_spend_usd`, and one
`total` (`since`, `usd`, `run_usd`, `scheduled_usd`, `scheduled_since`, `api_usd`,
`thread_spend_usd`, `verdicts`, `cost_per_verdict`: `usd` is the system's use, the eval run,
scheduled-task and API columns summed, never development's `thread_spend_usd`), at full
precision, `rates` (the display rates below) and `plan` when `site.json` names one.
`loop_jobs` (`as_of`, `points_per_week`, `usd_per_week`, and `big_parts`, the names of the parts over
`simplest_version` in `evals/automatic-spend.yml`) is the loop's own automatic jobs'
weekly meter use from `scripts/automatic_spend.py`, over `inputs/triggers.json`, the
`ROUTINE_FIRES_LEDGER` fires and `--workflows-root`; it is left out when either is unset (the
allowance guard then refuses evals rather than guess). When both are set and an in-loop task's rate
cannot be read, the build stops, names the task and writes no spend file: never push one without the block.
An in-loop task with no fire on its current model yet is priced at its dearest recorded fire, a
task never costed at all at the dearest in-loop fire; tasks scheduled on the owner's local machine are not counted; and
`scripts/explorer_public.py` never copies it. `eval_routine` (`as_of`, `points_per_fire`,
`usd_per_fire`, `fires`) is what one eval runner routine fire costs in its own session: the
median of its fires in the ledger's last 14 days on its current model, priced the same way. The
allowance guard charges it once per eval run priced from its own calls; it is left out when
no such fire is in the window, and the guard then falls back to `per_run_overrun` and says so. `scripts/explorer_public.py` never copies it either. No
session or thread row goes in. At `spend/weekly.json` on the results branch,
`scripts/explorer_public.py` copies it into the public document's `spend` (when
`evals/public-export.yml` sets `include_spend`), and the public Cost tab
shows it. A document without `spend` hides that panel. The eval columns of each week
(`eval_runs`, `run_points`, `run_usd`, `api_usd`) come from `scripts/spend_weeks.py`, which this
build and the explorer data build both run: the file is the daily snapshot, and the explorer
recomputes those four columns (and `total` and `rates.eval_usd_per_point` with them) from the
results tree at each ingest, adding the current week with its scheduled and development columns
null until the next refresh.

Fixture requests come from `fixture_queue` in the public document (all issue and
PR numbers are in skills-evals); no separate dataset carries them. The explorer's
Changes page shows them.

### Scheduled tasks, and development apart

Scheduled-task spend is the system's: `scripts/automatic_spend.py` over `inputs/triggers.json`,
the fire ledger and `--workflows-root` gives each task's runs a week (its cron, or its firing
workflow's) and its median run's approximate points on its current model, each run priced from
its token counts by model (`automatic_spend.fire_points`; a run with none at `evals/budget.yml`
`legacy_usd_per_point`). A week's `sched_points` is the sum over the tasks with a measured cost
(lane `meter`; the eval runner's spend is already in eval runs), from the week of the ledger's first recorded run
(earlier weeks read as no value) and for the current week's elapsed part only. It is an
estimate at today's schedules, not a count of past runs: the ledger sees only each task's last
run per refresh. Tasks not in `config/routines.json` are not read.

Project threads are development (the owner building and refining the system, 2026-11-17): never in
a system total, a per-verdict figure or the weekly system table. Their spend is attributed
from `session_costs.jsonl`: the rise in a session's cumulative cost between two samples is
spread evenly over the time between them, and cost before its first sample is spread from the
session's creation, which marks the week estimated. A project-made scheduled task runs as a
project thread; its session is left out of development when the fire ledger holds that
session id, and a run the ledger missed stays in development.

### Points, not dollars, for allowance spend

Both pages show spend drawn from the weekly Max allowance (eval runs fired by routines,
scheduled tasks, and development apart) only as approximate points, marked "≈"; spend paid
from the monthly API credit (API-billed eval runs) stays in dollars and never joins a points
total. No display rate is typed in anywhere:

- **Eval runs**: each ingested run under `routine-results/` is its trial summaries' token
  counts by type priced with the weight table `evals/usage-weights.lock` pins
  (`allowance_guard.run_points`, `harness/allowance_points.py`); a role with no token counts,
  or a run whose summaries cannot be priced, at `evals/budget.yml` `legacy_usd_per_point`
  (`build.py` exits with the reason when it is missing). The overrun the guard adds is a
  safety margin, not spend, so the pages leave it out.
- **Scheduled tasks**: the fire ledger's token counts per run, priced the same way (above).
- **Development (project threads)**: derived on every refresh by `thread_usd_per_point`: each
  complete week's account meter reading less that week's eval and scheduled-task points, against
  the week's thread dollars,
  summed over the weeks. The meter also counts use outside the project, so development points are
  an upper bound. With no reading yet there is no rate, and development points read as no value.

`spend/weekly.json` carries the weekly and total points (`run_points`, `scheduled_points`)
to the public document (and `scheduled_loop_points`, the part of `scheduled_points` that is the
loop's own tasks, which `scripts/loop_share.py` sets against that week's caps on the Evolution
tab), and `rates`: eval and scheduled-task dollars over their estimated
points (measured, for reference) and the development rate. `explorer/src/core/points.js`
shows a week or total's own points and converts a single run's dollars with the measured
rate, the only figure the explorer document holds in dollars.

Each week row also carries `table`, the id of the weight table its points are priced with
(`evals/usage-weights.lock`; [ADR 0019](../docs/decisions/0019-allowance-weights-are-dated-data-and-every-stored-figure-names-its-table.md)).

### Locked weeks

A past week is locked once (skills-evals#1274, W4): its row in `spend/weekly.json` gets a
`locked_at` stamp, and from then on nothing moves it, whether a later table, a pooled rate, a code
change or a late result. `scripts/spend_weeks.py` holds the rule. A week is locked at the first
refresh after it ended 7 days ago, when no eval fire of it still waits for ingest, and after 14 days
regardless. The refresh learns what waits from the `explorer` document's `fires_without_results`
(the successful eval fires of its last 14 days that no results came back for, as sweeps): a week
with no sweep in it, in a window that reaches the week's first day, has nothing waiting; a missing
block, a window that misses the week or a sweep in the week means a fire may wait, so the week
locks at 14 days. No older record of fires exists.

`build.py` reads the locked rows of `--results`' `spend/weekly.json` (the results branch's file),
writes each back unchanged (its own `table` and stamp included), and takes the week's columns for
the dashboard's week rows, the totals and the thread rate from the row, so a refresh recomputes none of them for a
locked week. Only the display rates (`rates`) still pool every run, and the development points of a
locked week follow the current thread rate, since no column of the row holds them. The explorer data
build (`spend_weeks.eval_weeks`) takes a locked week's four eval columns from its row too. The ingest
rejects a spend file that changes or drops a locked row of the file on the results branch
(`validate --results-ref`, and again in `place`); `locked_at` is not published in the explorer
document.

A degraded refresh locks nothing: with no session cost samples, no fire ledger or no
`routine-results/` in `--results`, no new week is stamped, and it locks at the next healthy refresh
(a week already locked stays so). The gate and the refresh share one test of a locked row
(`ingest_routine_results.is_locked_row`: a UTC stamp and a number in each figure column), and the
gate refuses a row that has a stamp without them.

**Recovery.** If a wrong figure was ever locked, the gate will not let a refresh correct it. Edit
that week's row in `spend/weekly.json` directly on `persistent/eval-results` (the owner's own commit
to that branch, which the spend gate does not judge; keep `locked_at`), and the next refresh copies
the corrected row. To unlock a week, delete its `locked_at` the same way.

## What stays hand-maintained, and why

Everything else comes from a read. These lists are in `config/` because no
source holds them:

| Config | Why no read can supply it |
|---|---|
| `snapshots.json` `cleanup` | A fixed list agreed once. Only items marked `waiting_on_you` are read, into the waiting list; the page has no cleanup table |
| `snapshots.json` `waiting_manual` | Asks that exist only in a conversation. Each drops automatically once its link reads closed or merged in `link_states.json` |
| `routines.json` | Each routine's plain-English `what`, `schedule` and `note`, and its `added` date (`YYYY-MM-DD`): a routine with `expect_every_hours` that has never run reads Late once twice that interval has passed since it. An optional `only_in_mode` (`continuous` or `on-demand`) marks a task that stops at once in the other eval mode, for the Setup tab. An optional `repos` list (`owner/name`) is the attached repositories the task's spec expects; the Routines table shows counts of missing and extra ones (health reads Check when they differ) and changes no task. Last run, next run, result and health are read. The run watch (Refresh, step 5a) reads this file as the list of scheduled tasks to watch and reports a task with no row here; a task fired on demand (`source.cron` `""`) carries `expect_every_hours` only when a workflow fires it on a fixed cadence that nothing holds back |
| `cancelled_runs.json` (optional) | Runs stopped on purpose, so the run watch (Refresh, step 5a) does not send them as failed. Nothing a read returns says a person stopped a run |
| `roster.json` | Plain-English `why` per model and the models just dropped. The list itself is read from `evals/roster.yml` |
| `site.json` | `explorer_url` (required: the https address of your ACSI Explorer, or `null` when there is none yet; `build.py` stops when it is missing or invalid), owner names, the project's thread link prefix, its channel id, title overrides, and the repos the refresh reads: `run_console_repos`, `loop_pr_repos`, `environment_review_repos`, `extra_workflows`, and `standing_yes_log` (the path of the standing-yes log, read by `refresh/copy_standing_yes.py`) |

## What waits on you

`waiting` collects, in order:

1. Open issues and PRs labeled `needs-owner` in every owner's repos (the fleet
   worker adds the label), skipping any labeled `on-hold`.
2. Runs waiting on a required environment review, only on the current head of
   an open PR. Older runs on the same branch stay `waiting` forever and decide
   nothing.
3. Threads in the `blocked` state.
4. Cleanup items marked `waiting_on_you`, grouped by reason.
5. `waiting_manual` items whose link is not closed or merged.

## Adopting it

1. Create the explorer first. Publish your own `explorer/dist/artifact/index.html` as a
   private claude.ai artifact, with `latest.json` from your results branch beside it. (If
   your explorer is already a website, skip this.)
2. Make the private dashboard folder, with no example rows in it:
   `python3 -I dashboard/refresh/new_folder.py <folder> --owner <you> --project <your claude.ai project id> --explorer-url <address>`.
   With no claude.ai project, give `--no-project` in place of `--project <id>`: the page then
   lists no threads, and a refresh has no steps 1 to 3. Leave `--explorer-url` out if you have no explorer yet. Add `--eval-runner <trig_ id>` and
   `--fleet-worker <trig_ id>` for the scheduled tasks you have. Every other task you want in the
   table is a row you add to `config/routines.json`; `config.example/` shows each file filled in, with
   invented data.
   Then make the branch that keeps what each scheduled run cost, unless it exists, in a clone of
   your `acsi-agentskills-private`:
   `git switch --orphan persistent/usage-events && mkdir -p spend && touch spend/routine-fires.jsonl && git add spend && git commit -m "Start the fire cost ledger" && git push -u origin HEAD`.
3. Build the data: run "Refresh" above by hand, from step 0 through step 7. `refresh.sh` needs three
   settings exported first: `DASHBOARD_HOME` (the folder from step 2), `ROUTINE_FIRES_LEDGER` (that
   branch's `spend/routine-fires.jsonl`) and `WORKFLOWS_ROOT` (the folder that holds your
   `_agent-guidance` clone). Refresh step 5 shows how to get the last two.
4. Create the dashboard from claude.ai's Dashboard artifact type, which its list of types calls
   "Data" (ask Claude to list the artifact types). Write these documents to it in one batch:
   - `dash/meta`: `{"title": "ACSI Dashboard"}`.
   - `files/index.html`: `page/index.html`, in the field `text`.
   - `datasets/<id>`: each entry of `page/datasets.json`, with your owner and repo names in the live
     queries. For each `file` entry, upload the file of that name that `refresh.sh` built (Refresh step 8
     says how), put the address it gets in place of `/_blob/<uploaded id>`, and add
     `"updated": {"at": "<now, UTC>", "by": "Claude"}`. Leave out `explorer_private` when there is no
     such file: most people have none.
   Then run `bash dashboard/refresh/mark_published.sh page`.
5. Keep it current. The scheduled task needs a claude.ai project, where its thread tools and your
   private folder are. With no project, keep the folder on your computer and run the refresh by hand
   when you want newer numbers. In a project, schedule `tasks/refresh.md` every 24 hours (7:29 AM ET; `REFRESH_INTERVAL_HOURS` in `build.py`).
6. The page's words are in `explorer/src/core/strings.js` (shared) and
   `explorer/src/private/strings.js` (this page only); rebuild after editing.
