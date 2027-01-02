"""A new user's first day: the count, its publishing, the explorer build and the first dashboard refresh.

Each of these once stopped on a real new account, one after the other, because
its own tests start from a system that already has history. This runs the
shipped workflows' own steps, in order, on the state setup leaves behind: one
owner, an empty private skills repo, a private repo-settings, no eval run, no
issue, and a results branch that holds only its README.

GitHub is stood in for: `gh` by a script that answers with empty lists, the
contents API by the same local repositories `git` clones from. No network.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

KIT = Path(__file__).resolve().parents[2]
OWNER = "acme-solo"
# starter folder -> the repo it becomes
TREES = {"skills-evals": "skills-evals", "agent-skills": "acsi-agentskills", "agent-guidance": "_agent-guidance",
         "agent-skills-private": "acsi-agentskills-private", "wsl-automation": "wsl-automation"}
RESULTS = "persistent/eval-results"

# gh: every list is empty, every workflow exists. An unknown command fails.
GH = r'''#!/usr/bin/env python3
import base64, json, os, subprocess, sys
args = sys.argv[1:]
with open(os.environ["GH_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(args) + "\n")
if args[:2] == ["issue", "list"]:
    print("[]"); sys.exit()
if args[:2] in (["issue", "create"], ["label", "create"]):
    print("https://github.com/acme-solo/skills-evals/issues/1"); sys.exit()
if args[:1] != ["api"]:
    sys.exit(f"gh: the stand-in has no answer for {args[:2]}")
takes = ("-X", "--method", "-f", "-F", "--jq", "-H", "-q", "--input")
path = next(a for i, a in enumerate(args[1:], 1) if not a.startswith("-") and args[i - 1] not in takes).split("?")[0]
parts = path.strip("/").split("/")
if parts[0] == "search":
    doc = {"total_count": 0, "incomplete_results": False, "items": []}
elif parts[0] == "users":
    doc = [{"full_name": "acme-solo/" + r, "private": False} for r in os.environ["GH_PUBLIC"].split()]
elif parts[0] != "repos":
    sys.exit(f"gh: the stand-in has no answer for {path}")
elif parts[3:4] == ["contents"]:
    git = ["git", "--git-dir", f"{os.environ['DAY_ONE_REMOTES']}/{parts[1]}/{parts[2]}.git", "show", "main:" + "/".join(parts[4:])]
    found = subprocess.run(git, capture_output=True)
    if found.returncode:
        print("gh: Not Found (HTTP 404)", file=sys.stderr); sys.exit(1)
    if any("raw" in a for a in args):
        sys.stdout.buffer.write(found.stdout); sys.exit()
    doc = {"content": base64.b64encode(found.stdout).decode()}
elif parts[-1] == "runs":
    doc = {"total_count": 0, "workflow_runs": []}
elif parts[-1] == "workflows":
    doc = {"total_count": 0, "workflows": []}
elif parts[-2] == "workflows":
    doc = {"state": "active", "created_at": "2027-01-01T00:00:00Z"}
elif len(parts) == 3:
    doc = {"full_name": "/".join(parts[1:]), "private": parts[2] not in os.environ["GH_PUBLIC"].split(), "default_branch": "main"}
elif parts[-1] in ("issues", "pulls", "labels"):
    doc = []
else:
    print("gh: Not Found (HTTP 404)", file=sys.stderr); sys.exit(1)
if "--slurp" in args:
    doc = [doc]
out = json.dumps(doc)
for flag in ("--jq", "-q"):
    if flag in args:
        out = subprocess.run(["jq", "-rc", args[args.index(flag) + 1]], input=out, text=True, capture_output=True, check=True).stdout.rstrip("\n")
if out:
    print(out)
'''

# Loaded by every python3 a step starts: the contents API, on the local repositories.
CONTENTS_API = r'''
import base64, io, json, os, subprocess, tempfile, urllib.error, urllib.parse, urllib.request
REMOTES = os.environ.get("DAY_ONE_REMOTES")
def git(repo, *args, data=None, env=None):
    return subprocess.run(["git", "--git-dir", f"{REMOTES}/{repo}.git", *args], input=data, capture_output=True,
                          env={**os.environ, **(env or {})})
def answer(request, timeout=None, **_):
    url = urllib.parse.urlsplit(request.full_url)
    parts = url.path.strip("/").split("/", 4)
    if url.netloc != "api.github.com" or parts[0] != "repos" or parts[3] != "contents":
        raise AssertionError(f"no stand-in for {request.get_method()} {request.full_url}")
    repo, path = "/".join(parts[1:3]), parts[4]
    if request.get_method() == "GET":
        ref = urllib.parse.parse_qs(url.query)["ref"][0]
        sha = git(repo, "rev-parse", "-q", "--verify", f"{ref}:{path}").stdout.decode().strip()
        if not sha:
            raise urllib.error.HTTPError(request.full_url, 404, "Not Found", {}, io.BytesIO(b"{}"))
        body = {"sha": sha, "content": base64.encodebytes(git(repo, "cat-file", "blob", sha).stdout).decode()}
    else:
        new = json.loads(request.data)
        ref = "refs/heads/" + new["branch"]
        blob = git(repo, "hash-object", "-w", "--stdin", data=base64.b64decode(new["content"])).stdout.decode().strip()
        with tempfile.TemporaryDirectory() as tmp:
            index = {"GIT_INDEX_FILE": tmp + "/index"}
            git(repo, "read-tree", ref, env=index)
            git(repo, "update-index", "--add", "--cacheinfo", f"100644,{blob},{path}", env=index)
            tree = git(repo, "write-tree", env=index).stdout.decode().strip()
        commit = git(repo, "commit-tree", tree, "-p", ref, "-m", new["message"]).stdout.decode().strip()
        done = git(repo, "update-ref", ref, commit)
        assert done.returncode == 0, done.stderr
        body = {"commit": {"sha": commit}}
    return io.BytesIO(json.dumps(body).encode())
if REMOTES:
    urllib.request.urlopen = answer
'''

# The front page as text, from the page's own source and the data file.
FRONT_PAGE = r'''
import { readFileSync } from "node:fs";
const [src, doc] = process.argv.slice(2);
const { summaryView } = await import(`${src}/src/views/front.js`);
const { textOf } = await import(`${src}/src/core/h.js`);
console.log(textOf(summaryView(JSON.parse(readFileSync(doc, "utf-8")), { route: { name: "summary", id: null }, url: null })));
'''


class DayOne(unittest.TestCase):
    """One fixture, one test: each step needs what the one before it published."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.remotes, self.work, self.bin = (self.tmp / n for n in ("remotes", "work", "bin"))
        for folder in (self.work, self.bin, self.tmp / "site", self.tmp / "home"):
            folder.mkdir()
        (self.bin / "gh").write_text(GH, encoding="utf-8")
        (self.bin / "gh").chmod(0o755)
        (self.tmp / "site" / "sitecustomize.py").write_text(CONTENTS_API, encoding="utf-8")
        config = self.tmp / "gitconfig"
        config.write_text(
            f'[url "file://{self.remotes}/"]\n\tinsteadOf = https://github.com/\n'
            "[user]\n\tname = You\n\temail = you@example.com\n[init]\n\tdefaultBranch = main\n"
            '[protocol "file"]\n\tallow = always\n', encoding="utf-8")
        keep = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "GITHUB_", "GH_"))}
        self.env = {**keep, "PATH": f"{self.bin}:{os.environ['PATH']}", "HOME": str(self.tmp / "home"),
                    "PYTHONPATH": str(self.tmp / "site"), "PYTHONDONTWRITEBYTECODE": "1",
                    "DAY_ONE_REMOTES": str(self.remotes), "GIT_CONFIG_GLOBAL": str(config), "GIT_CONFIG_NOSYSTEM": "1",
                    "GH_LOG": str(self.tmp / "gh.log"), "GH_TOKEN": "none",
                    "GH_PUBLIC": "skills-evals acsi-agentskills _agent-guidance wsl-automation"}
        for starter, repo in TREES.items():
            self.make_repo(starter, repo)
        # create-repos.sh's results branch: one orphan commit with a README.
        seed = self.work / "results-seed"
        self.git(self.work, "init", "-q", str(seed))
        (seed / "README.md").write_text("Results\n", encoding="utf-8")
        self.push(seed, "skills-evals", RESULTS, "Create the results branch")

    def git(self, cwd: Path, *args: str) -> str:
        done = subprocess.run(["git", *args], cwd=cwd, env=self.env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, f"git {args}: {done.stderr}")
        return done.stdout.strip()

    def push(self, folder: Path, repo: str, branch: str, title: str) -> None:
        self.git(folder, "add", "-A")
        self.git(folder, "commit", "-q", "-m", title)
        self.git(folder, "push", "-q", f"https://github.com/{OWNER}/{repo}.git", f"HEAD:refs/heads/{branch}")

    def make_repo(self, starter: str, repo: str) -> None:
        """A repo as setup leaves it: the starter's tracked files under one owner's name."""
        tree = self.work / f"seed-{repo}"
        tree.mkdir()
        listed = subprocess.run(["git", "ls-files", "-z", f"starter/{starter}"], cwd=KIT, capture_output=True, check=True).stdout
        pack = subprocess.run(["tar", "-C", str(KIT), "--null", "-T", "-", "-cf", "-"], input=listed,
                              capture_output=True, check=True).stdout
        subprocess.run(["tar", "-C", str(tree), "--strip-components=2", "-xf", "-"], input=pack, check=True)
        subprocess.run([sys.executable, "-I", str(KIT / "bootstrap/lib/substitute.py"), str(tree), "--owner", OWNER,
                        "--owner-two", OWNER, "--name", "Acme Solo", "--loop-bot", "acme-loop[bot]"],
                       check=True, capture_output=True)
        self.git(self.work, "init", "-q", "--bare", str(self.remotes / OWNER / f"{repo}.git"))
        self.git(self.work, "init", "-q", str(tree))
        self.push(tree, repo, "main", f"Add the {starter} starter files")

    # ---------------------------------------------------- a small job runner
    def checkout(self, job: Path, given: dict, outputs: dict) -> None:
        repo = given.get("repository", f"{OWNER}/skills-evals")
        args = ["clone", "-q"]
        if "ref" in given and "${{" not in given["ref"]:
            args += ["-b", given["ref"]]
        self.git(job, *args, f"https://github.com/{repo}.git", given.get("path", "."))

    def run_job(self, workflow: str, name: str) -> Path:
        """Run one job's steps as the runner would; `uses:` steps other than a checkout are skipped."""
        doc = yaml.safe_load((self.work / "seed-skills-evals/.github/workflows" / workflow).read_text(encoding="utf-8"))
        job = self.tmp / "jobs" / f"{workflow}-{name}"
        job.mkdir(parents=True)
        temp = self.tmp / "runner-temp"  # one for all jobs: an artifact is then already where its download puts it
        temp.mkdir(exist_ok=True)
        head = self.git(self.work / "seed-skills-evals", "rev-parse", "HEAD")
        known = {"github.token": "none", "github.run_id": "1", "github.sha": head,
                 "github.server_url": "https://github.com", "github.repository": f"{OWNER}/skills-evals",
                 "vars.REGISTRY_READ_APP_CLIENT_ID": "id", "secrets.REGISTRY_READ_APP_PEM": "pem"}
        outputs: dict[str, str] = {}

        def fill(text: str) -> str:
            return re.sub(r"\$\{\{\s*(.+?)\s*\}\}", lambda m: {**known, **outputs}.get(m[1], ""), str(text))

        for step in doc["jobs"][name]["steps"]:
            condition = re.fullmatch(r"(steps\.[\w.-]+) == 'true'", step.get("if", "")) if "if" in step else None
            self.assertTrue("if" not in step or condition, f"{name}: this test does not know the condition {step.get('if')!r}")
            if condition and outputs.get(condition[1]) != "true":
                continue
            if "uses" in step:
                if step["uses"].startswith("actions/checkout@"):
                    self.checkout(job, step["with"], outputs)
                continue
            if "pip install" in step["run"]:
                continue
            out = self.tmp / "step-output"
            out.write_text("", encoding="utf-8")
            self.assertNotIn("${{", step["run"])
            done = subprocess.run(
                ["bash", "-e", "-c", step["run"]], cwd=job / step.get("working-directory", "."), capture_output=True, text=True,
                env={**self.env, **{k: fill(v) for k, v in step.get("env", {}).items()}, "GITHUB_OUTPUT": str(out),
                     "GITHUB_STEP_SUMMARY": str(self.tmp / "summary"), "GITHUB_WORKSPACE": str(job),
                     "RUNNER_TEMP": str(temp), "GITHUB_REPOSITORY": f"{OWNER}/skills-evals", "GITHUB_RUN_ID": "1"})
            self.assertEqual(done.returncode, 0, f"{workflow} {name}, step {step['name']!r}:\n{done.stdout}\n{done.stderr}")
            self.assertNotIn("unavailable (exit", done.stdout, step["name"])
            for line in out.read_text(encoding="utf-8").splitlines():
                key, _, value = line.partition("=")
                outputs[f"steps.{step['id']}.outputs.{key}"] = value
        return job

    def published(self, path: str) -> dict:
        return json.loads(self.git(self.remotes / OWNER / "skills-evals.git", "show", f"{RESULTS}:{path}"))

    def test_the_first_results_and_the_first_refresh(self) -> None:
        self.run_job("skill-coverage.yml", "census")
        self.run_job("skill-coverage.yml", "publish")
        counts = {r["name"]: r["counts"]["total"] for r in self.published("coverage/latest.json")["registries"]}
        self.assertGreater(counts["acsi-agentskills"], 0)
        self.assertEqual(counts["acsi-agentskills-private"], 0)

        self.run_job("explorer-data.yml", "build")
        self.run_job("explorer-data.yml", "publish")
        explorer = self.published("explorer/latest.json")
        self.assertEqual(explorer["schema_version"], 1)
        self.assertEqual((explorer["removed_skills"], explorer["guidance"]["removed"]), ([], []), "nothing was ever removed here")
        front = self.front_page()
        self.assertIn("None evaluated yet.", front)
        self.assertIn("Nothing has been evaluated yet.", front)
        self.assertNotIn("One column each", front, "a note on reading a chart that is not there")
        for job in ("queue-alerts", "copy-alerts", "cross-checks", "trace-triggers"):
            self.run_job("explorer-data.yml", job)
        filed = [args for line in (self.tmp / "gh.log").read_text().splitlines()
                 if (args := json.loads(line))[:2] == ["issue", "create"]]
        self.assertEqual(filed, [], "a new system has nothing to report")

        self.refresh()

    def front_page(self) -> str:
        """The explorer's front page as text."""
        doc = self.tmp / "latest.json"
        doc.write_text(json.dumps(self.published("explorer/latest.json")), encoding="utf-8")
        script = self.tmp / "front.mjs"
        script.write_text(FRONT_PAGE, encoding="utf-8")
        done = subprocess.run(["node", str(script), str(self.work / "seed-skills-evals/explorer"), str(doc)],
                              env=self.env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def refresh(self) -> None:
        """dashboard/README.md, "Adopting it" and "Refresh", with nothing of its own in the folder yet."""
        side = self.tmp / "side"
        side.mkdir()
        for repo in ("skills-evals", "acsi-agentskills-private", "_agent-guidance"):
            self.git(side, "clone", "-q", f"https://github.com/{OWNER}/{repo}.git")
        ledger = side / "ledger.jsonl"
        ledger.touch()
        home = side / "dashboard"
        tools = side / "skills-evals" / "dashboard" / "refresh"
        env = {**self.env, "DASHBOARD_HOME": str(home), "ROUTINE_FIRES_LEDGER": str(ledger),
               "WORKFLOWS_ROOT": str(side), "REFRESH_WORK": str(side / "built")}
        made = subprocess.run([sys.executable, str(tools / "new_folder.py"), str(home), "--owner", OWNER, "--no-project",
                               "--eval-runner", "trig_A1"], env=env, capture_output=True, text=True)
        self.assertEqual(made.returncode, 0, made.stderr)
        live = {"trig_A1": {"enabled": True, "cron_expression": "", "next_run_at": None, "last_run": None,
                            "created_at": "2027-01-01T00:00:00Z"}}
        done = subprocess.run(["bash", str(tools / "refresh.sh"), json.dumps(live), "{}"], env=env, capture_output=True, text=True)
        said = f"{done.stdout}\n{done.stderr}"
        self.assertEqual(done.returncode, 0, said)
        self.assertNotIn("Traceback", said)
        self.assertNotIn("reads failed", said)
        waiting = json.loads((side / "built" / "ds_now" / "waiting.json").read_text(encoding="utf-8"))
        self.assertEqual([row["item"] for row in waiting], ["Nothing waiting on you"])


if __name__ == "__main__":
    unittest.main()
