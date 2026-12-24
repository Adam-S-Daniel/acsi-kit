"""Collect workflow runs (7 days), the workflows' own names, and merge routine runs into
$DASHBOARD_HOME/inputs/run_stream.json. Repos come from config/site.json run_console_repos;
dashboard/build.py keeps only the loop's runs (scripts/loop_activity.py).
usage: python3 collect_runs.py '<json list of {trigger_id,name,fired_at,finished_at,status}>'"""
import json, re, subprocess, sys, time, datetime as dt
import os
H = os.environ.get("DASHBOARD_HOME") or sys.exit("DASHBOARD_HOME is not set: export it as the private dashboard folder (config/, inputs/, ds/, watch/) and run again.")
H = os.path.abspath(H)
INP = os.path.join(H, "inputs/run_stream.json")
REPOS = json.load(open(os.path.join(H, "config/site.json"))).get("run_console_repos") or sys.exit(
    "config/site.json has no run_console_repos: list the owner/repo names whose workflow runs the run console shows.")
now = dt.datetime.now(dt.timezone.utc); since = (now - dt.timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
try: old = json.load(open(INP))
except Exception: old = {}
wf, errs = {}, []
for r in REPOS:
    for page in range(1, 11):
        try:
            for attempt in range(3):  # GitHub answers 5xx now and then (2026-11-13 14:03Z run): retry those twice
                out = subprocess.run(["gh", "api", f"repos/{r}/actions/runs?per_page=100&page={page}&created=>={since}"],
                                     capture_output=True, text=True, timeout=60)
                if out.returncode == 0 or attempt == 2 or not re.search(r"HTTP 5\d\d", out.stderr): break
                time.sleep(5 * (attempt + 1))
            if out.returncode: errs.append(f"{r}: exit {out.returncode}"); break
            runs = json.loads(out.stdout)["workflow_runs"]
        except Exception as e:
            errs.append(f"{r}: {type(e).__name__}"); break
        for x in runs:
            wf[x["html_url"]] = {"repo": r, "workflow": x["name"], "path": x.get("path"), "head_branch": x.get("head_branch"),
                                 "event": x["event"], "status": x["status"],
                                 "conclusion": x["conclusion"], "created_at": x["created_at"], "updated_at": x["updated_at"],
                                 "html_url": x["html_url"], "display_title": x["display_title"]}
        if len(runs) < 100: break
# The workflow definitions' own names: build.py judges a run by them, never by its title.
names = dict(old.get("workflow_names") or {})
for r in REPOS:
    out = subprocess.run(["gh", "api", f"repos/{r}/actions/workflows?per_page=100"],
                         capture_output=True, text=True, timeout=60)
    try:
        for w in json.loads(out.stdout)["workflows"] if out.returncode == 0 else []:
            names[f'{r}:{w["path"]}'] = w["name"]
    except Exception as e:
        errs.append(f"{r}: workflows {type(e).__name__}")
    if out.returncode:
        errs.append(f"{r}: workflows exit {out.returncode}")
# keep earlier-collected runs for repos that failed this pass
for x in old.get("workflow_runs", []):
    if x["html_url"] not in wf and x["created_at"] >= since and any(e.startswith(x["repo"] + ":") for e in errs):
        wf[x["html_url"]] = x
# An eval fire the allowance guard or the eval pause refused is cancelled by its own
# `end-refused` job: build.py shows it as held back, not as a problem. One that cannot
# be read stays an unexplained cancellation, and is asked for again next time.
known = {x["html_url"] for x in old.get("workflow_runs", []) if x.get("refused")}
for x in wf.values():
    if x["conclusion"] != "cancelled" or x["path"] != ".github/workflows/routine-eval-fire.yml": continue
    if x["html_url"] not in known:
        out = subprocess.run(["gh", "api", f'repos/{x["repo"]}/actions/runs/{x["html_url"].rsplit("/", 1)[-1]}/jobs'],
                             capture_output=True, text=True, timeout=60)
        try: jobs = json.loads(out.stdout)["jobs"] if out.returncode == 0 else []
        except (ValueError, KeyError): jobs = []
        if not any(j["name"] == "end-refused" and j.get("started_at") and j.get("conclusion") != "skipped" for j in jobs): continue
    x["refused"] = True
rr = {f'{x["trigger_id"]}@{x["fired_at"]}': x for x in old.get("routine_runs", []) if x["fired_at"] >= since}
for x in json.loads(sys.argv[1] if len(sys.argv) > 1 else "[]"):
    rr[f'{x["trigger_id"]}@{x["fired_at"]}'] = x
json.dump({"collected_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "errors": errs, "workflow_names": names,
           "workflow_runs": sorted(wf.values(), key=lambda x: x["created_at"], reverse=True),
           "routine_runs": sorted(rr.values(), key=lambda x: x["fired_at"], reverse=True)}, open(INP, "w"), indent=1)
bad = [x for x in wf.values() if x["conclusion"] in ("failure", "timed_out", "startup_failure")]
print(f"workflow runs {len(wf)}, routine runs {len(rr)}, errors {errs}, failures {len(bad)}")
