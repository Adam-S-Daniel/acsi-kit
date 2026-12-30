# Skills

## The registry

[`acsi-agentskills`](../starter/agent-skills/README.md) is a Claude Code
plugin marketplace (`.claude-plugin/marketplace.json`) with four plugins,
grouped by audience and runtime. `acsi-anything-anywhere` and
`acsi-coding-anywhere` are cloud-safe and enabled by default.
`acsi-coding-local` and `acsi-non-coding-local` are machine-bound and
opt-in. A skill is a folder, `plugins/<plugin>/skills/<skill>/`, holding a
`SKILL.md`, and the same file works in Codex and any agent that reads the
Agent Skills format. A plugin can also carry hooks. `acsi-anything-anywhere`
ships the fleet-guidance fetch and a hook that blocks any APPROVE review and
any GitHub write without the agent marker.

The marketplace has a fifth entry, `example-site-platform`, which shows a
federated plugin served from another repo. Point it at one of your repos or
remove it. Removing it retires the name, so that change needs the review
below.

The kit ships its skills in tiers ([choosing optional
content](#choosing-optional-content)). Four core skills are always in the
registry: `workflow-path-audit`, `skills-doctor`,
`github-actions-repo-settings`, and `vendor-release-impact-issues`. They are
copied unchanged from the owner's registry into `acsi-coding-anywhere`, and
their eval fixtures are in `skills-evals` (`evals/<skill>/`), so the loop
has something to measure on day one. `bootstrap/add-content.sh` adds the
optional ones. The template is `templates/skill/` in the registry (a
`SKILL.md` and a `PURPOSE.md` with `<placeholders>`). It sits outside
`plugins/`, so nothing loads, lists, or locks it. To add your own skill:

1. Copy `templates/skill/` to `plugins/<plugin>/skills/<skill>/`, fill in
   the `SKILL.md`, and use `PURPOSE.md` to record the incident or pattern
   behind it.
2. Add it to `scripts/plugin_layout.json`, the canonical list of which
   plugin ships which skill, and add an entry to `docs/skill-impact.md`.
3. Give it at least one eval fixture in `skills-evals` (`evals/<skill>/`). A
   skill joins the registry only with a green `with_skill` arm
   ([evals](evals-and-loop.md#fixtures)). `workflow-path-audit`'s fixtures
   are the worked example.

Once a skill ships, its folder name is a one-way door: a consumer's
`skills.lock` keys on it, and the marketplace has no `renames` map. The
required `pytest` job enforces this in two ways.
`scripts/check_skill_gates.py` fails a pull request whose new, edited, or
removed `SKILL.md` lacks its `PURPOSE.md`, its `docs/skill-impact.md` entry,
or an eval line. `scripts/check_one_way_doors.py` fails one that removes,
renames, or moves a shipped skill or plugin, or reuses a retired name
(`scripts/shipped_names.json` is the ledger), unless its description ends an
adversarial review with `Adversarial-review: pass <link>`
([`docs/one-way-doors.md`](../starter/agent-skills/docs/one-way-doors.md)).
The registry's `AGENTS.md` says what else each change needs.

**Durable machines** add the marketplace once and get the enabled plugins.
`install-machine.sh` runs the registry's `setup.sh --owner-machine`, which
writes both marketplaces and the plugins into `~/.claude/settings.json`
([machines](machine.md#install-on-each-durable-machine)).

## Choosing optional content

Every skill, guidance section, and git-hook check the kit ships belongs to
one of three tiers, listed in
[`bootstrap/content-catalog.json`](../bootstrap/content-catalog.json):

- **Core**: what the rest of the system depends on. It is always in
  `starter/`, and automatic retirement never removes it
  ([evals](evals-and-loop.md#the-loop)). The loop can remove anything else
  you add, based on its eval verdict or because nobody uses it.
- **Recommended**: what most adopters want. That is two skills
  (`review-bash-ci-reliability`, `disarm-inherited-reach`), four safety
  sections, and three sections on everyday working, pasted-config and git
  habits.
- **Opinionated**: a particular way of working that may not match yours.
  That is two skills (`writing-adrs`, `finding-unknowns`), four guidance
  sections, and the `rules-dir` git hook. Each item's `details` text says
  what it does and when it clashes with how you work.

The optional items live in [`library/`](../library/README.md), each with
everything it needs: the skill folder, section text, or check code, plus its
eval fixtures, weekly schedule rows, eval-coverage row, impact-log entry,
and tests. Step 1 of the quick start, `setup-base.sh`, adds the recommended
items to your copy of `starter/` before any tree is copied to GitHub. To
choose otherwise, pass it `--items`, or run this first:

```bash
bash bootstrap/add-content.sh --items recommended --dry-run    # what would change
bash bootstrap/add-content.sh --items recommended,writing-adrs # add them
bash bootstrap/add-content.sh --items none                     # add nothing
```

The script is idempotent and refuses an id the catalog doesn't offer. It
rebuilds the files generated from what it changed (the guidance mirror in
every repo, `AGENTS.md`, the section byte counts, the registry's README
table, and `skills.lock`) and records your choices beside `status.sh`'s
state file. If you run it after the repos exist, it changes only `starter/`
and lists the repos that need a pull request. The `/adopt` skill asks these
questions for you.

## Cloud sessions and skills.lock

A cloud session starts with no plugins. Instead, each repo commits a
`skills.lock` (the registry, an immutable commit, the bundles, and a sha256
per skill) and receives the `skills-bootstrap.sh` SessionStart hook from the
sync. At session start, the hook fetches the locked skills, checks every
digest, and copies them into `~/.claude/skills`. On a durable machine it
does nothing. In a session opened on several repos it installs the union of
every lock, which requires a setup script in the cloud environment ([cloud
environments](machine.md#cloud-environments)).

Until you regenerate them, the exports' locks pin the owner's registry, or
forty zeros in the registries themselves ([the skills
locks](generated-files.md#the-skills-locks)). After that,
`_agent-guidance`'s `skills-lock-bump.yml` uses the `guidance-sync` App to
re-pin every consumer's lock and the hook pin four times a day and, with
evals, whenever your registry's `main` changes.

## Plugin runtime review

A pull request that changes how a plugin runs code (its hooks, `bin/`, a
package install, plugin settings, or a script a hook calls) waits on the
`plugin-runtime-review` environment, which only you can approve ([ADR
0016](../starter/agent-skills/docs/decisions/0016-open-plugin-folders-and-gate-runtime-changes-on-owner-approval.md)).
`plugin-runtime-review.yml` runs on `pull_request_target`, so it judges a
pull request with the base branch's code. Its `detect` job decides whether a
change matters, and an ordinary change passes at once. It publishes the
required `plugin-runtime-approval` check. When a pull request is waiting,
open the waiting job's page, read the change, and approve or reject it
there. Never approve it for an agent.

## The privacy check

The registries' predecessor was retired because its git history contained
personal data. Now each repo's required `agent-checks` job scans every pull
request and push against a denylist of your real name, emails, hosts, and
private ids, never your GitHub login or the public handle in `OWNER_NAME`:
the lines the change adds, its commit messages and author identities, its
branch name, and the pull request's title and body. The list is the
repository secret `PRIVACY_DENYLIST`, never a file in a repo. The scan
prints only the place and the pattern's number, never the match.

`setup-base.sh` stores the secret, and it stays required: on the base track
this scan is the only check in CI that reads the list on every pull request.
On your machine, the pre-push `privacy` check and the write-marker hook read
a local copy ([guidance](guidance.md)). A missing secret does not block
anything. The scan then checks nothing and only adds
a warning, as it does on a fork's pull request, which never gets the
secret. The scan never rereads the whole tree, so a pattern you add later
checks only changes made after it. The `privacy-comment-alert` workflow scans issues and comments
with the same secret and also only warns without it. `skills-evals`, on the
evals track, is where the secret is enforced: its required `test` job scans
every tracked file and fails closed without it, so `add-evals.sh` stores it
there right after creating the repo. `set-secrets.sh` stores it
in `acsi-agentskills`, `_agent-guidance`, `repo-settings` and
`wsl-automation`, and in `skills-evals` once that repo exists. For another repo, run
`gh secret set PRIVACY_DENYLIST --repo <you>/<repo> < <file>`.
`acsi-agentskills-private` is the exception: the repo is private and no
script stores the secret there, so its `agent-checks.yml` does not pass it
to the scan, which only warns there.

Write the list to `~/.config/privacy-denylist.txt`, outside every repo, with
one regular expression per line (run `mkdir -p ~/.config` first if that
folder is missing, as it can be on a Mac). That is the file this machine's own checks
read: the pre-push `privacy` check and the write-marker hook
([guidance](guidance.md)), and the session miner
([machines](machine.md#scheduled-jobs-wsl-automation)). Kept anywhere else
without `PRIVACY_DENYLIST_FILE` naming it, those checks look only for this
machine's own names, and the miner refuses to run. Store it before the
first starter pull request: each starter pull request adds every file of
its starter, so its scan reads them all. Each line is a Python regular
expression, matched in any letter case. Blank lines
and lines that start with `#` are skipped. List your real name, emails, hosts,
and private ids. Never list your GitHub login or the public handle in
`OWNER_NAME`: `copy-starter.sh` writes them, and the Apps' names built from
them, into dozens of starter files, so every scan that reads the list would
fail on every pull request. `set-secrets.sh` refuses a line that matches any
of them, naming the line's number and the `fleet.env` key it matched. A
sample, with invented values:

```text
# your real name
river[ ._-]?quinn
# email domains and machine names
example\.net
example-laptop
```

A plain word is a valid pattern, so start with the literal names and add a
character class only where the same name is spelled several ways. Escape a
`.` in a domain (`\.`), or it matches any character.

```bash
bash bootstrap/set-secrets.sh --only privacy --denylist ~/.config/privacy-denylist.txt
```

The script refuses a path inside a git work tree, checks that every line
compiles, and sends the file to `gh` on stdin. To scan a branch before you
push it, run
`bash .githooks/agent-checks ci "$(git rev-parse origin/main)" HEAD`
in any of your clones (it reads the same file). Give the base as a commit id: the scan reads the
lines the range adds only from a hex base, and from any other it reads only
the last commit's. It scans the range's added lines and its commit messages
and identities, and runs the other CI checks too; the branch name and the
pull request's title and body are scanned only in CI. Everything in the public repos uses invented
data: `example.com`, made-up names, and `<user>` placeholders.

Commit under a public name too. The kit's own commits (`create-repos.sh`,
`copy-starter.sh`, `regenerate.sh`) use `OWNER_NAME` and your GitHub noreply address,
`<id>+<login>@users.noreply.github.com`, never git's own `user.name` and
`user.email`, which may be your real name and a private email. A commit's
name and email stay in public history for good, and once your list names
your real name, the scan flags every commit that carries it. Use the same
identity for the commits you make in these repos:

```bash
git config --global user.name '<OWNER_NAME>'
git config --global user.email "$(gh api user --jq .id)+$(gh api user --jq .login)@users.noreply.github.com"
```

(or set both without `--global` in each clone of these repos).
`bash bootstrap/preflight.sh` warns while git's global identity is not a
noreply address, or matches your local list; it does not read a clone's own
identity, so with per-clone settings it keeps warning.

GitHub makes commits for you too, such as the merge when you merge a pull
request in the browser, and gives them your profile's name and your commit
email. Before you merge the first starter pull request, on GitHub: in
Settings, Emails, turn on "Keep my email addresses private"; in Settings,
Public profile, make Name your `OWNER_NAME` handle or leave it empty.

## The private registry and lessons

[`acsi-agentskills-private`](../starter/agent-skills-private/README.md) is
packaged the same way, for skills that are personal rather than reusable.
Its `persistent/lessons` branch holds the lesson records the session miner
writes from your transcripts on your machine
([machines](machine.md#scheduled-jobs-wsl-automation)). With evals,
`skills-evals`' daily draft lane reads them with the `registry-read` App,
ranks them alongside the `skill-proposal` issues you file in
`acsi-agentskills`, and turns one proposal a day into a draft skill or, when
a check would do, a hook proposal ([evals](evals-and-loop.md#the-loop)).
