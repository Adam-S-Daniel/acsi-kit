# Names and terms

The one home for what the self-improvement system and its parts are called, in
every repo that builds or describes it. Pages, docs, comments, pull request text
and issue text all use the words in the first column.

## Names

| Name | What it is | Do not write |
|---|---|---|
| **ACSI** | Automatic continuous self-improvement: the whole system. Hard checks, skills, guidance and memory, the evals that measure them, the loop that changes them, and the pages that show it. Spell it out at its first mention on a page; after that, "ACSI" with no "the" | self-improvement system, self-improvement project, continuous improvement system |
| **the ACSI loop**, then **the loop** | The part of ACSI that runs on its own: signal, proposal, eval, verdict, then merge or remove | improvement loop, self-improvement loop, evals loop |
| **ACSI Explorer** | The public page, [example-site-a/tools/evals](https://example-site-a/tools/evals/): the window into ACSI | Improvement Loop Explorer, Evals Explorer |
| **ACSI Dashboard** | The private companion of the explorer, a claude.ai artifact: what waits on the owner, what is running, and private use and cost | Self-Improvement Project Dashboard, project dashboard, evals dashboard |
| **ACSI Kit** (the repo is `acsi-kit`) | [ACSI, packaged](https://github.com/Adam-S-Daniel/acsi-kit) for anyone to set up | adopt kit |

"ACSI" alone is the system, never one page or one repo. "Skill improvement" and
"guidance improvement" name two modes of the loop, not the loop.

## Terms

The second column is for code, data and the engineering docs. Those words have
exact meanings there ([`rules.md`](rules.md)), and renaming a data key or a
label would break its readers, so they stay. Say the first word to a reader of
a page, a README or a message.

| Say | In code and data | Meaning |
|---|---|---|
| **target** | `subject` | What is measured: a hard check, a skill or a guidance section |
| **hard check** | `agent-checks`, `check` | A rule a computer enforces in git hooks and again in CI. Not "git-hook check" or "agent check". The CI jobs a pull request must pass are **CI checks** |
| **check** | `objective` check | Inside an eval only: one yes-or-no condition that scores an attempt |
| **eval** | `fixture` | One practice task plus the checks that score it. A fixture is its files |
| **eval run** | `pair`, `run` | One eval on one target and one model, several trials in each arm. Never "test": a test is a code test or a named experiment |
| **eval start** | `fire` | The loop launching one eval run |
| **trial** | `trial` | One attempt at the task by one model |
| **model and task** | `cell` | One eval on one model, where eval runs add up to a verdict |
| **verdict** | `verdict` | What the evals decided about a target: keep it, remove it, or nothing yet. An ADR is a *decision record*, and only that is a "decision" |
| **remove** | `retire` | Take a target out. Not "cut" or "retire" |
| **scheduled task** | `routine` | A Claude session that starts on a schedule. claude.ai used to call them routines, and file names still do |
| **Loop worker**, **Fleet worker** | `loop-worker`, `fleet-worker` | Two scheduled tasks. The first does ACSI's own queue, the second general upkeep |
| **point** | `points` | 1% of the Claude plan's weekly allowance. A change in a pass rate is in **percentage points**, always in full |

## What keeps its old words

Dated records say what was true when they were written, and nobody edits them
to match: decision records, forecasts, evidence, impact logs and eval reports.
So do strings a program reads, such as commit trailers, labels, branch names
and the "edited by the improvement loop" line in `docs/skill-impact.md`.

`test/issues/test_issue_terminology.py` fails when a name from the last column
of the first table comes back anywhere else in this repo.
