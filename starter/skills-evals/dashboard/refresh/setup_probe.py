"""Read GitHub for the Setup tab: which repositories, files, workflows, secrets and the rest exist.

    DASHBOARD_HOME=<private dashboard folder> python3 dashboard/refresh/setup_probe.py
    python3 dashboard/refresh/setup_probe.py --out setup.json             # on your own computer
    DASHBOARD_HOME=... python3 dashboard/refresh/setup_probe.py --merge setup.json

What to read comes from dashboard/setup.yml. Each answer is a reading with its
time in $DASHBOARD_HOME/inputs/setup_probe.json. A read that is refused keeps
the last answer, with the time that answer was true, until setup_status.py calls
it too old. A cloud session may not list secrets, variables or environments, so
run this once on your own computer, where `gh` is signed in as you, and merge the
file it writes. Only names are kept, never a value: of a variable it keeps just
whether it is `none`, which means switched off.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import setup_status  # noqa: E402

#: Runs looked through for the last one that reached a proving step. Most runs of a fire workflow skip it.
RUNS_READ = 40
ENDED = {"success": "in", "failure": "failing", "timed_out": "failing", "startup_failure": "failing"}

Reading = dict[str, Any]


class Refused(Exception):
    """GitHub did not answer the question: no access, or an error."""


class Github:
    """`gh api`, remembering each answer. None is a 404."""

    def __init__(self, owner: str) -> None:
        self.owner = owner
        self.seen: dict[str, Any] = {}

    def get(self, path: str) -> Any:
        if path not in self.seen:
            self.seen[path] = self._read(f"repos/{self.owner}/{path}")
        if isinstance(self.seen[path], Refused):
            raise self.seen[path]
        return self.seen[path]

    def _read(self, path: str) -> Any:
        status = ""
        for attempt in range(3):
            p = subprocess.run(["gh", "api", path], capture_output=True, text=True, check=False)
            if p.returncode == 0:
                return json.loads(p.stdout)
            status = (re.search(r"HTTP (\d+)", p.stderr) or ["", ""])[1]
            if status == "404":
                return None
            if not status.startswith("5"):
                break
            time.sleep(2 * (attempt + 1))
        return Refused(f"HTTP {status or 'error'}")


def names(gh: Github, repo: str, env: str, kind: str) -> dict[str, Any] | None:
    """Secrets or variables of a repository or environment by name; None when that environment does not exist."""
    base = f"{repo}/environments/{quote(env, safe='')}" if env else f"{repo}/actions"
    out: dict[str, Any] = {}
    page = 1
    while True:
        doc = gh.get(f"{base}/{kind}s?per_page=30&page={page}")
        if doc is None:
            return None
        found = doc[f"{kind}s"]
        out.update({x["name"]: x for x in found})
        if len(out) >= doc["total_count"] or not found:
            return out
        page += 1


def mentions(gh: Github, repo: str, workflow: str, name: str) -> bool:
    """Whether the workflow reads this name. A missing workflow counts as yes: then nothing shows it is not needed."""
    doc = gh.get(f"{repo}/contents/.github/workflows/{workflow}")
    return doc is None or name in base64.b64decode(doc["content"]).decode("utf-8", "replace")


def read_step(gh: Github, repo: str, workflow: str, job: str, step: str, since: str | None) -> Reading | None:
    """The newest run where the step ran to an end. `since`: the last answer's time, past which nothing is new."""
    doc = gh.get(f"{repo}/actions/workflows/{workflow}/runs?status=completed&per_page={RUNS_READ}")
    for run in (doc or {}).get("workflow_runs", []):
        if since and run["created_at"] <= since:
            return None
        jobs = gh.get(f"{repo}/actions/runs/{run['id']}/jobs?per_page=100") or {}
        ends = [s.get("conclusion") for j in jobs.get("jobs", []) if j["name"].startswith(job)
                for s in j.get("steps") or [] if s["name"].startswith(step)]
        ends = [ENDED[e] for e in ends if e in ENDED]
        if ends:
            bad = "failing" in ends
            return {"state": "failing" if bad else "in", "at": run["created_at"], "url": run["html_url"],
                    "detail": "The last run that used it failed" if bad else "Last used by a run that worked"}
    return None


def read_workflow(gh: Github, repo: str, name: str, now: str) -> Reading:
    doc = gh.get(f"{repo}/actions/workflows/{name}")
    if doc is None:
        return {"state": "missing", "detail": "No such workflow", "at": now}
    url = f"https://github.com/{gh.owner}/{repo}/actions/workflows/{name}"
    if doc["state"] != "active":
        return {"state": "off", "detail": "Switched off on GitHub", "at": now, "url": url}
    runs = (gh.get(f"{repo}/actions/workflows/{name}/runs?status=completed&per_page=30") or {}).get("workflow_runs", [])
    # A pull request's own failing run says nothing about the workflow on main.
    run = next((r for r in runs if r["event"] != "pull_request" and r["conclusion"] in ENDED), None)
    if not run:
        return {"state": "in", "detail": "On, and has not finished a run lately", "at": now, "url": url}
    bad = ENDED[run["conclusion"]] == "failing"
    return {"state": "failing" if bad else "in", "detail": "Its last run failed" if bad else "Last ran",
            "at": now, "shown_at": run["created_at"], "url": run["html_url"]}


def read(gh: Github, key: str, now: str, since: str | None) -> Reading | None:
    """One reading, or None when there is nothing new. Raises Refused when GitHub will not say."""
    kind, repo, *rest = key.split("|")
    web = f"https://github.com/{gh.owner}/{repo}"
    here = gh.get(repo)
    if here is None:
        if kind == "step":
            return None
        return {"state": "missing", "detail": "No such repository" if kind == "repo" else f"No repository {repo}", "at": now}
    yes = {"state": "in", "detail": "Found", "at": now}
    if kind == "repo":
        return {**yes, "url": web}
    if kind == "step":
        return read_step(gh, repo, *rest, since)
    if kind == "workflow":
        return read_workflow(gh, repo, rest[0], now)
    if kind in ("secret", "variable"):
        env, name, used_in = rest
        if used_in and not mentions(gh, repo, used_in, name):
            return {"state": "in", "detail": "Not needed: its workflow does not ask for it", "at": now}
        found = names(gh, repo, env, kind)
        # An environment's job also sees the repository's own.
        if env and name not in (found or {}):
            found = names(gh, repo, "", kind)
        if name not in (found or {}):
            return {"state": "missing", "detail": "Not set", "at": now}
        off = kind == "variable" and str(found[name].get("value", "")).strip().lower() == "none"
        return {"state": "off", "detail": "Switched off", "at": now} if off else yes
    path, url = {
        "file": (f"{repo}/contents/{quote(rest[0])}", f"{web}/blob/{here['default_branch']}/{rest[0]}"),
        "branch": (f"{repo}/branches/{quote(rest[0], safe='')}", f"{web}/tree/{rest[0]}"),
        "environment": (f"{repo}/environments/{quote(rest[0], safe='')}", f"{web}/settings/environments"),
    }[kind]
    if gh.get(path) is None:
        return {"state": "missing", "detail": "Not found", "at": now}
    return {**yes, "url": url}


def probe(gh: Github, keys: list[str], old: dict[str, Reading], now: str) -> tuple[dict[str, Reading], list[str]]:
    """Every key's newest answer, and the keys GitHub would not answer. A key setup.yml dropped goes."""
    out, refused = {}, []
    for key in keys:
        before = old.get(key)
        try:
            got = read(gh, key, now, (before or {}).get("at") if key.startswith("step|") else None)
        except Refused:
            refused.append(key)
            got = None
        if got or before:
            out[key] = got or before
    return out, refused


def merge(mine: dict[str, Reading], other: dict[str, Reading], keys: list[str]) -> dict[str, Reading]:
    """The newer answer for each key setup.yml still has."""
    out = {}
    for key in keys:
        both = [r[key] for r in (mine, other) if key in r]
        if both:
            out[key] = max(both, key=lambda r: r["at"])
    return out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, help="write here instead of under DASHBOARD_HOME")
    ap.add_argument("--merge", type=Path, help="add the answers in this file, and read nothing")
    a = ap.parse_args(argv)
    home = os.environ.get("DASHBOARD_HOME")
    if not a.out and not home:
        sys.exit("DASHBOARD_HOME is not set: export it as the private dashboard folder, or pass --out")
    path = a.out or Path(home) / "inputs" / setup_status.PROBE_FILE
    doc = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    keys = setup_status.reads(setup_status.manifest())
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    old = doc.get("readings") or {}
    if a.merge:
        readings, refused = merge(old, json.loads(a.merge.read_text(encoding="utf-8"))["readings"], keys), []
    else:
        readings, refused = probe(Github(setup_status.owner()), keys, old, now)
    path.write_text(json.dumps({"read_at": now, "readings": readings}, indent=1) + "\n", encoding="utf-8")
    print(f"SETUP: {len(readings)} of {len(keys)} answered, {len(refused)} refused this time")


if __name__ == "__main__":
    main()
