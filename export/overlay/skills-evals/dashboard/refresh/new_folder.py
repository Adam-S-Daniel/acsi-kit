#!/usr/bin/env python3
"""Make a new private dashboard folder: config/ from your own names, and empty inputs/, ds/ and watch/.

usage: new_folder.py <folder> --owner <GitHub login>
           (--project <claude.ai project id> | --no-project)
           [--owner-two <login>] [--explorer-url <https address>]
           [--eval-runner <trig_ id>] [--fleet-worker <trig_ id>]

config.example/ holds invented rows, to show each file's shape. Copied as it
is, those rows show on the page as real: things waiting on you, late tasks.
This writes the same files with none of them. It never changes a folder that
already has a config/. With --no-project, `project_channel_id` is null and
refresh.sh lists no threads. Added by the adoption kit's export.
"""

import argparse
import json
import re
import sys
from pathlib import Path

LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\Z")
PROJECT = re.compile(r"[A-Za-z0-9_-]+\Z")
TRIGGER = re.compile(r"trig_[A-Za-z0-9]+\Z")


def shape(pattern: re.Pattern, what: str):
    def check(value: str) -> str:
        if not pattern.match(value):
            raise argparse.ArgumentTypeError(f"not a {what}: {value!r}")
        return value
    return check


def site(owner: str, owners: list[str], project: str | None, explorer_url: str | None) -> dict:
    repo = lambda name: f"{owner}/{name}"
    return {
        "report_base": f"https://github.com/{repo('skills-evals')}/blob/persistent/eval-results/",
        "thread_url": f"https://claude.ai/code/project/{project}?thread=" if project else None,
        "thread_titles": {},
        "project_channel_id": project,
        "github_owners": owners,
        "environment_review_repos": [repo("acsi-agentskills"), repo("repo-settings")],
        "run_console_repos": [repo(n) for n in ("skills-evals", "acsi-agentskills", "_agent-guidance", "repo-settings")],
        "loop_pr_repos": [repo("acsi-agentskills"), repo("_agent-guidance")],
        "extra_workflows": [[repo("_agent-guidance"), "fleet-worker-fire.yml"]],
        "explorer_url": explorer_url,
    }


def routines(owner: str, eval_runner: str | None, fleet_worker: str | None) -> list[dict]:
    """At least one row: the page reads an empty list as a failed load."""
    actions = f"https://github.com/{owner}/skills-evals/actions/workflows/"
    rows = [{"name": "Explorer data", "what": "Builds the data behind the explorer page", "schedule": "Daily",
             "source": {"kind": "workflow", "repo": f"{owner}/skills-evals", "workflow": "explorer-data.yml"},
             "expect_every_hours": 24, "note": "", "link": actions + "explorer-data.yml"}]
    if eval_runner:
        rows.append({"name": "Eval runner", "what": "Runs one eval when GitHub Actions fires it", "schedule": "On demand",
                     "source": {"kind": "trigger", "id": eval_runner, "cron": ""}, "note": "",
                     "link": actions + "routine-eval-fire.yml"})
    if fleet_worker:
        rows.append({"name": "Fleet worker", "what": "Works the issues labeled agent-ready", "schedule": "When GitHub Actions fires it",
                     "source": {"kind": "trigger", "id": fleet_worker, "cron": ""}, "note": "",
                     "link": f"https://github.com/{owner}/_agent-guidance/actions/workflows/fleet-worker-fire.yml"})
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("folder", type=Path)
    ap.add_argument("--owner", required=True, type=shape(LOGIN, "GitHub login"))
    ap.add_argument("--owner-two", type=shape(LOGIN, "GitHub login"))
    where = ap.add_mutually_exclusive_group(required=True)
    where.add_argument("--project", type=shape(PROJECT, "project id"))
    where.add_argument("--no-project", action="store_true", help="you have no claude.ai project, so no threads are listed")
    ap.add_argument("--explorer-url")
    ap.add_argument("--eval-runner", type=shape(TRIGGER, "scheduled task id (trig_...)"))
    ap.add_argument("--fleet-worker", type=shape(TRIGGER, "scheduled task id (trig_...)"))
    args = ap.parse_args(argv)
    if args.explorer_url is not None and not re.match(r"https://[^\s/]+", args.explorer_url):
        ap.error("--explorer-url must be an https address")
    config = args.folder / "config"
    if config.exists():
        print(f"STOP: {config} exists already, so nothing was changed. Edit its files by hand.", file=sys.stderr)
        return 1
    owners = [args.owner] + ([args.owner_two] if args.owner_two else [])
    files = {
        "site.json": site(args.owner, owners, args.project, args.explorer_url),
        "routines.json": routines(args.owner, args.eval_runner, args.fleet_worker),
        "snapshots.json": {"cleanup": [], "waiting_manual": []},
        "roster.json": {"link": f"https://github.com/{args.owner}/skills-evals/blob/main/evals/roster.yml",
                        "why": {}, "dropped": []},
    }
    for name in ("inputs", "ds", "watch"):
        (args.folder / name).mkdir(parents=True, exist_ok=True)
    (args.folder / "watch" / "log.md").touch()
    config.mkdir()
    for name, value in files.items():
        (config / name).write_text(json.dumps(value, indent=1) + "\n", encoding="utf-8")
    print(f"made {args.folder}: config/ ({', '.join(files)}), inputs/, ds/, watch/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
