#!/usr/bin/env python3
"""check-kit-update-workflow.py: the kit-update workflow template keeps its rules.

bootstrap/templates/kit-update.yml is what an adopter adds to their own
_agent-guidance repo (docs/kit-updates.md). Parsed with PyYAML, never scanned:

  * it triggers only on schedule and workflow_dispatch (so it has no
    pull_request or push path to filter), and the workflow token is
    `contents: read`;
  * no `run:` script holds a `${{ }}` expression (the rendered command is
    echoed to the log; values arrive through `env:`);
  * every `uses:` is a release tag that the starter's own actions.lock locks;
  * the token mint asks only for permissions the guidance-sync App already has
    (APPS in lib/common.sh), at no higher level;
  * the "pick the version" step, run with a fake git, follows the newest release
    tag (numeric order, not text order), else a pinned full commit, never
    main, and with neither does nothing;
  * the fleet.env it writes loads under lib/common.sh's load_config.

Usage: check-kit-update-workflow.py <kit root>. Prints "N assertions passed";
exits 1 on any failure.
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

KIT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[2]
passes = fails = 0


def check(desc: str, ok: bool) -> None:
    global passes, fails
    if ok:
        passes += 1
    else:
        fails += 1
        print(f"FAIL: {desc}")


wf = yaml.safe_load((KIT / "bootstrap/templates/kit-update.yml").read_text(encoding="utf-8"))
on = wf.get(True, wf.get("on"))  # PyYAML reads the key `on` as True
check("triggers are schedule and workflow_dispatch only", set(on) == {"schedule", "workflow_dispatch"})
check("the workflow token is contents: read", wf["permissions"] == {"contents": "read"})
check("one job", list(wf["jobs"]) == ["kit-update"])
steps = wf["jobs"]["kit-update"]["steps"]
for s in steps:
    check(f"{s.get('name', s.get('uses'))}: no ${{{{ }}}} in a run script", "${{" not in s.get("run", ""))

lock = yaml.safe_load((KIT / "starter/agent-guidance/.github/workflows/actions.lock").read_text(encoding="utf-8"))
locked = {u for uses in lock["workflows"].values() for u in uses}
for s in steps:
    if "uses" in s:
        check(f"{s['uses']} is a tag the starter's actions.lock locks", s["uses"].lower() in {u.lower() for u in locked})

# The App's permissions, from lib/common.sh.
apps = subprocess.run(["bash", "-c", '. "$1"; printf "%s\\n" "${APPS[@]}"', "_", str(KIT / "bootstrap/lib/common.sh")],
                      capture_output=True, text=True, check=True).stdout.splitlines()
app_perms = next(json.loads(a.split("|")[1]) for a in apps if a.startswith("guidance-sync|"))
mint = next(s for s in steps if str(s.get("uses", "")).startswith("actions/create-github-app-token@"))
asked = {k[len("permission-"):].replace("-", "_"): v for k, v in mint["with"].items() if k.startswith("permission-")}
rank = {"read": 1, "write": 2}
check("the mint step asks for explicit permissions", bool(asked))
for perm, level in asked.items():
    check(f"guidance-sync has {perm}: {level}", rank.get(app_perms.get(perm), 0) >= rank[level])
check("the mint step names the App by APP_CLIENT_ID and APP_PRIVATE_KEY",
      mint["with"]["client-id"] == "${{ vars.APP_CLIENT_ID }}" and mint["with"]["private-key"] == "${{ secrets.APP_PRIVATE_KEY }}")


def run_step(name: str, env: dict, cwd: str, extra_path: str = "") -> subprocess.CompletedProcess:
    step = next(s for s in steps if s.get("name") == name)
    e = {"PATH": extra_path + os.environ["PATH"], "GITHUB_OUTPUT": f"{cwd}/out", "RUNNER_TEMP": cwd,
         "KIT_URL": "https://github.com/example-kit/acsi-kit", **env}
    Path(f"{cwd}/out").write_text("", encoding="utf-8")
    return subprocess.run(["bash", "-c", step["run"]], env=e, cwd=cwd, capture_output=True, text=True)


def outputs(cwd: str) -> dict:
    return dict(l.split("=", 1) for l in Path(f"{cwd}/out").read_text(encoding="utf-8").splitlines() if "=" in l)


def pick(tags: list, pinned: str, recorded: str = "") -> tuple:
    with tempfile.TemporaryDirectory() as d:
        fake = Path(d) / "bin"
        fake.mkdir()
        listing = "".join(f"0123456789012345678901234567890123456789\trefs/tags/{t}\n" for t in tags)
        (fake / "git").write_text(f"#!/usr/bin/env bash\ncat <<'EOF'\n{listing}EOF\n", encoding="utf-8")
        (fake / "git").chmod(0o755)
        (Path(d) / ".github").mkdir()
        if recorded:
            (Path(d) / ".github/kit-version").write_text(recorded + "\n", encoding="utf-8")
        p = run_step("Pick the kit version to follow", {"KIT_PINNED_COMMIT": pinned}, d, f"{fake}:")
        return p.returncode, outputs(d)


rc, o = pick(["v1.9.0", "v1.10.0", "v1.2.3", "nightly", "v2.0.0-rc1"], "", "v1.9.0")
check("the newest release tag is followed, in numeric order", rc == 0 and o.get("ref") == "v1.10.0" and o.get("run") == "true")
check("the recorded version is read from .github/kit-version", o.get("recorded") == "v1.9.0")
check("the kit's owner/name is derived from KIT_URL", o.get("kit_repo") == "example-kit/acsi-kit")
pin = "a" * 40
rc, o = pick([], pin)
check("with no tag, the pinned commit is followed", rc == 0 and o.get("ref") == pin and o.get("run") == "true")
rc, o = pick(["v1.0.0"], pin)
check("a tag wins over the pin", o.get("ref") == "v1.0.0")
rc, o = pick([], "main")
check("a branch name is not a pin: nothing runs", rc == 0 and o == {"run": "false"})
rc, o = pick([], "")
check("no tag and no pin: nothing runs, and the step still succeeds", rc == 0 and o == {"run": "false"})

with tempfile.TemporaryDirectory() as d:
    p = run_step("Pick the kit version to follow", {"KIT_URL": "https://example.com/x/y", "KIT_PINNED_COMMIT": ""}, d)
    check("a KIT_URL that is not a github.com repo URL is refused", p.returncode == 1)

# fleet.env from variables loads under the kit's own loader.
def write_env(env: dict) -> tuple:
    with tempfile.TemporaryDirectory() as d:
        p = run_step("Write fleet.env from repository variables", env, d)
        text = Path(d, "fleet.env").read_text(encoding="utf-8") if Path(d, "fleet.env").exists() else ""
        loads = subprocess.run(["bash", "-c", '. "$1"; load_config "$2" && printf "%s|%s|%s" "$CFG_OWNER" "$CFG_PLAN" "$CFG_TIME_ZONE"',
                                "_", str(KIT / "bootstrap/lib/common.sh"), f"{d}/fleet.env"], capture_output=True, text=True)
        return p.returncode, text, loads
good = {"OWNER": "example-owner", "OWNER_TWO": "", "OWNER_NAME": "Example Owner", "PLAN": "free", "CLAUDE_PLAN": "pro", "TIME_ZONE": "UTC"}
rc, text, loads = write_env(good)
check("the written fleet.env loads", rc == 0 and loads.stdout == "example-owner|free|UTC")
check("an empty variable writes no line", "OWNER_TWO" not in text)
rc, text, loads = write_env({**good, "PLAN": ""})
check("a missing KIT_PLAN fails and names it", rc == 1)
rc, text, loads = write_env({**good, "OWNER_NAME": "Evil\nPLAN=paid"})
check("a value with a newline is refused", rc == 1)

print(f"{passes} assertions passed" + (f", {fails} failed" if fails else ""))
sys.exit(1 if fails else 0)
