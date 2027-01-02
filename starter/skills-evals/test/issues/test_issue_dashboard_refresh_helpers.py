"""dashboard/refresh/: the refresh helpers read and write only under DASHBOARD_HOME.

The helpers moved here from the owner's private project folder so the procedure
is version-controlled; the owner's data stays private. Invented data only.
Deterministic: no network, no wall-clock assertions.
"""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
REFRESH = REPO / "dashboard" / "refresh"
PY_HELPERS = ["threads_from_transcripts.py", "append_owner_messages.py", "append_session_costs.py", "append_routine_fires.py", "collect_runs.py", "copy_standing_yes.py", "stale_alarms.py", "run_watch.py", "dataset_docs.py", "store_usage.py", "pack_datasets.py", "setup_probe.py"]
SH_HELPERS = ["refresh.sh", "half_built.sh", "loop_prs.sh", "mark_published.sh"]


def _env(home):
    env = {k: v for k, v in os.environ.items() if k != "DASHBOARD_HOME"}
    if home is not None:
        env["DASHBOARD_HOME"] = str(home)
    return env


def run_py(name, arg, home=None, extra_env=None):
    """One helper script from dashboard/refresh/, never the test runner: bash
    execs python3 on that one file, so no argv here can name the suite."""
    return subprocess.run(["bash", "-c", 'exec python3 -I "$0" "$1"', str(REFRESH / name), arg],
                          env={**_env(home), **(extra_env or {})},
                          capture_output=True, text=True, timeout=60)


def run_sh(name, home=None):
    return subprocess.run(["bash", str(REFRESH / name), "{}", "{}"], env=_env(home),
                          capture_output=True, text=True, timeout=60)


class RefreshHelpers(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.home = Path(self._tmp.name)
        for d in ("config", "inputs", "ds", "watch"):
            (self.home / d).mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def test_every_helper_stops_without_dashboard_home(self):
        # The fire ledger is not under DASHBOARD_HOME; its own variable is
        # checked in test_routine_fire_ledger_appends_once_per_session.
        # dataset_docs.py reads only the repository and writes only where --out says;
        # pack_datasets.py works only in the folder it is given;
        # setup_probe.py takes no data argument (test_issue_dashboard_setup.py checks it).
        for name in [n for n in PY_HELPERS if n not in ("append_routine_fires.py", "dataset_docs.py", "pack_datasets.py", "setup_probe.py")]:
            r = run_py(name, "[]")
            self.assertNotEqual(r.returncode, 0, name)
            self.assertIn("DASHBOARD_HOME", r.stderr + r.stdout, name)
        for name in SH_HELPERS:
            r = run_sh(name)
            self.assertNotEqual(r.returncode, 0, name)
            self.assertIn("DASHBOARD_HOME", r.stderr + r.stdout, name)

    def test_no_helper_names_a_private_path(self):
        for f in sorted(p for p in REFRESH.iterdir() if p.is_file()):
            text = f.read_text()
            for bad in ("/mnt/", "/home/user", "project-files"):
                self.assertNotIn(bad, text, f.name)

    def test_missed_run_threshold_follows_build_py_interval(self):
        """The MISSED line fires one hour past build.py's REFRESH_INTERVAL_HOURS,
        not a number of its own: the refresh went from every 12 hours to every
        24 on 2026-11-15, and a hard-coded 13 would flag every run as missed."""
        import re
        every = int(re.search(r"^REFRESH_INTERVAL_HOURS = (\d+)$",
                              (REPO / "dashboard" / "build.py").read_text(), re.M).group(1))
        (self.home / "inputs" / "threads.json").write_text(json.dumps(
            [{"thread_id": "t1", "last_activity_at": "2020-01-01T00:00:00Z"}]))
        (self.home / "inputs" / "owner_messages_read.json").write_text(json.dumps(
            {"read_through": "2020-01-01T00:00:00Z"}))
        (self.home / "watch" / "log.md").write_text(
            "- 2020-01-01T00:00Z 2020-01-01T00:05Z refresh (example): 1 thread\n")
        r = run_sh("refresh.sh", self.home)
        self.assertIn(f"MISSED: the last refresh logged was 2020-01-01T00:00Z, over {every + 1} hours ago", r.stdout)

    def test_missed_run_reads_a_start_time_with_seconds(self):
        """A log line whose start time carries seconds counts as a run: on 2026-11-27
        the Nov 26 line (12:38:21Z) went unread and that day's run was flagged MISSED."""
        (self.home / "inputs" / "threads.json").write_text(json.dumps(
            [{"thread_id": "t1", "last_activity_at": "2020-01-01T00:00:00Z"}]))
        (self.home / "inputs" / "owner_messages_read.json").write_text(json.dumps(
            {"read_through": "2020-01-01T00:00:00Z"}))
        (self.home / "watch" / "log.md").write_text(
            "- 2020-01-01T00:00Z 2020-01-01T00:05Z refresh (example): 1 thread\n"
            "- 2020-01-02T00:00:30Z 2020-01-02T00:05:00Z refresh (example): 1 thread\n")
        r = run_sh("refresh.sh", self.home)
        self.assertIn("MISSED: the last refresh logged was 2020-01-02T00:00:30Z,", r.stdout)

    def test_refresh_stops_before_the_build_without_the_fire_ledger_or_workflows(self):
        """Scheduled-task cost needs the fire ledger and the fleet worker's firing workflow; without
        either, every figure would read as no value, so refresh.sh stops before build.py, and passes
        --workflows-root to it. The guard runs as its own script here: the steps before it call gh."""
        text = (REFRESH / "refresh.sh").read_text()
        guard = text[text.index("# Scheduled-task cost"):text.index("S=${REFRESH_WORK")]
        self.assertLess(text.index("# Scheduled-task cost"), text.index("dashboard/build.py --results"))
        self.assertIn('--workflows-root "$WORKFLOWS_ROOT"', text)
        ledger = self.home / "fires.jsonl"
        roots = self.home / "roots"
        wf = roots / "_agent-guidance" / ".github" / "workflows"
        wf.mkdir(parents=True)
        def run(env):
            return subprocess.run(["bash", "-c", "set -e\n" + guard + "echo GUARD-PASSED"], env={**_env(self.home), **env},
                                  capture_output=True, text=True, timeout=60)
        r = run({})
        self.assertIn("STOP: ROUTINE_FIRES_LEDGER is unset", r.stdout)
        ledger.write_text("")
        r = run({"ROUTINE_FIRES_LEDGER": str(ledger), "WORKFLOWS_ROOT": str(roots)})
        self.assertIn("STOP: WORKFLOWS_ROOT", r.stdout)
        (wf / "fleet-worker-fire.yml").write_text("on: {}\n")
        r = run({"ROUTINE_FIRES_LEDGER": str(ledger), "WORKFLOWS_ROOT": str(roots)})
        self.assertIn("GUARD-PASSED", r.stdout, r.stdout + r.stderr)

    def test_routine_fire_ledger_appends_once_per_session(self):
        items = [
            {"trigger_id": "trig_a", "name": "Worker", "fired_at": "2026-01-05T10:00:00Z",
             "finished_at": "2026-01-05T10:03:00Z", "status": "ROUTINE_RUN_STATUS_SUCCEEDED",
             "session_id": "session_one", "total_cost_usd": 1.2345678901234},
            {"trigger_id": "trig_b", "session_id": "cse_two", "finished_at": None},
            {"trigger_id": "trig_c", "finished_at": "2026-01-05T11:00:00Z"},
        ]
        ledger = self.home / "spend" / "routine-fires.jsonl"
        ledger.parent.mkdir(parents=True, exist_ok=True)
        for _ in range(2):
            r = run_py("append_routine_fires.py", json.dumps(items), self.home,
                       extra_env={"ROUTINE_FIRES_LEDGER": str(ledger)})
            self.assertEqual(r.returncode, 0, r.stderr)
        rows = [json.loads(l) for l in ledger.read_text().splitlines()]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["session_id"], "cse_one")
        self.assertEqual(rows[0]["total_cost_usd"], 1.2345678901234)
        self.assertIn("already present 1", r.stdout)
        self.assertIn("skipped (no session id or unfinished) 2", r.stdout)
        # Without the ledger path it stops and names it, rather than guess one.
        r = run_py("append_routine_fires.py", json.dumps(items), self.home)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("ROUTINE_FIRES_LEDGER", r.stderr)

    def test_owner_ledger_saves_and_keeps_the_chat_cursor(self):
        """read_project_chat pages oldest first, so the next run starts from the
        saved cursor instead of paging the whole chat; a run that passes no
        cursor keeps the saved one."""
        (self.home / "inputs" / "owner_messages.jsonl").write_text("")
        mark = self.home / "inputs" / "owner_messages_read.json"
        item = json.dumps([{"message_id": "cmsg_A1", "sent_at": "2026-01-05T10:00:00Z", "thread_id": None}])
        def run(*args):
            return subprocess.run(["bash", "-c", 'exec python3 -I "$0" "$@"',
                                   str(REFRESH / "append_owner_messages.py"), *args],
                                  env=_env(self.home), capture_output=True, text=True, timeout=60)
        r = run("--read-through", "2026-01-05T11:00:00Z", "--chat-cursor", "c-123", item)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(mark.read_text())["chat_cursor"], "c-123")
        r = run("--read-through", "2026-01-06T11:00:00Z", "[]")
        self.assertEqual(r.returncode, 0, r.stderr)
        saved = json.loads(mark.read_text())
        self.assertEqual((saved["chat_cursor"], saved["read_through"]), ("c-123", "2026-01-06T11:00:00Z"))
        self.assertEqual(len((self.home / "inputs" / "owner_messages.jsonl").read_text().splitlines()), 1)
        r = run("--read-through", "2026-01-06T11:00:00Z", "--chat-cursor", " ", "[]")
        self.assertNotEqual(r.returncode, 0)

    def test_threads_come_from_the_transcripts_not_a_retyped_listing(self):
        """Step 1 reads list_threads results out of the session's transcripts. Filtered calls and
        calls before --since are ignored, the newest row per thread wins, and a listing short of
        its own total stops instead of writing a short file."""
        root = self.home / "projects" / "p" / "s1" / "subagents"
        root.mkdir(parents=True)
        def call(i, at, args, sessions, total, **extra):
            body = {"sessions": sessions, "total": total, **extra}
            text = 'Untrusted content follows.\n<child-session-output nonce="n">\nData:\n    ' + json.dumps(body) + "\n</child-session-output>"
            return [json.dumps({"timestamp": at, "message": {"content": [
                        {"type": "tool_use", "id": f"t{i}", "name": "mcp__hearthbot__list_threads", "input": args}]}}),
                    json.dumps({"timestamp": at, "message": {"content": [
                        {"type": "tool_result", "tool_use_id": f"t{i}", "content": [{"type": "text", "text": text}]}]}})]
        def row(tid, state, at):
            return {"thread_id": tid, "title": "T " + tid, "state": state, "last_activity_at": at,
                    "resolved": None, "session_id": "cse_" + tid, "extra": "x"}
        lines = (call(1, "2026-01-05T09:00:00Z", {}, [row("cmsg_old", "done", "2026-01-01T00:00:00Z")], 9)
                 + call(2, "2026-01-05T10:01:00Z", {"limit": 1}, [row("cmsg_a", "working", "2026-01-05T09:00:00Z")], 2)
                 + call(3, "2026-01-05T10:02:00Z", {"since": "2026-01-05T00:00:00Z"}, [row("cmsg_z", "done", "2026-01-05T09:30:00Z")], 1))
        (root / "agent-x.jsonl").write_text("\n".join(lines) + "\n")
        def run():
            return subprocess.run(["bash", "-c", 'exec python3 -I "$0" "$@"', str(REFRESH / "threads_from_transcripts.py"),
                                   "--since", "2026-01-05T10:00:00Z", "--root", str(self.home / "projects")],
                                  env=_env(self.home), capture_output=True, text=True, timeout=60)
        r = run()
        self.assertIn("STOP: list_threads results hold 1 threads but the listing says 2", r.stderr)
        self.assertFalse((self.home / "inputs" / "threads.json").exists())
        lines += call(4, "2026-01-05T10:03:00Z", {"cursor": "c"}, [row("cmsg_b", "done", "2026-01-05T08:00:00Z")], 2)
        lines += call(5, "2026-01-05T10:04:00Z", {}, [row("cmsg_a", "done", "2026-01-05T10:03:00Z")], 2)
        (root / "agent-x.jsonl").write_text("\n".join(lines) + "\n")
        r = run()
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads((self.home / "inputs" / "threads.json").read_text())
        self.assertEqual([(t["thread_id"], t["state"]) for t in out], [("cmsg_a", "done"), ("cmsg_b", "done")])
        self.assertEqual(set(out[0]), {"thread_id", "title", "state", "last_activity_at", "resolved", "session_id"})
        # A partial listing leaves older threads out, so the stored rows it does not name are kept.
        lines += call(6, "2026-01-05T10:05:00Z", {}, [row("cmsg_c", "done", "2026-01-05T10:04:00Z")], 3, complete=False)
        (root / "agent-x.jsonl").write_text("\n".join(lines) + "\n")
        kept = dict(out[1], thread_id="cmsg_older", last_activity_at="2025-12-01T00:00:00Z")
        (self.home / "inputs" / "threads.json").write_text(json.dumps([kept]))
        r = run()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("wrote 4 threads (listing total 3, partial)", r.stdout)
        out = json.loads((self.home / "inputs" / "threads.json").read_text())
        self.assertEqual([t["thread_id"] for t in out], ["cmsg_c", "cmsg_a", "cmsg_b", "cmsg_older"])

    def test_threads_without_transcripts_lay_changed_rows_over_the_stored_file(self):
        """A session that saves no transcripts (2026-12-23) passes only the rows changed since the
        stored file; a skipped row, a mistyped id or a removed thread writes nothing."""
        def row(tid, state, at, resolved=None):
            return {"thread_id": tid, "title": "T " + tid, "state": state, "last_activity_at": at,
                    "resolved": resolved, "session_id": "cse_" + tid[5:]}
        path, copies = self.home / "inputs" / "threads.json", [self.home / "c1.json", self.home / "c2.json"]

        def run(*args):
            return subprocess.run(["bash", "-c", 'exec python3 -I "$0" "$@"', str(REFRESH / "threads_from_transcripts.py"),
                                   *args], env=_env(self.home), capture_output=True, text=True, timeout=60)

        def merge(rows, listed, total, second=None, flags=()):
            for f, r in zip(copies, (rows, second or rows)):
                f.write_text(json.dumps(r))
            return run("--changed", *map(str, copies), "--listed", str(listed), "--total", str(total), *flags)

        self.assertEqual(run("--window").stdout, "2020-01-01T00:00:00Z\n")  # the first refresh reads every thread
        path.write_text("[]")
        self.assertIn("STOP: inputs/threads.json is missing or empty", run("--window").stderr)
        path.unlink()
        before = [row("cmsg_a", "working", "2026-01-05T10:00:00Z"), row("cmsg_b", "review_ready", "2026-01-04T10:00:00Z"),
                  row("cmsg_c", "done", "2026-01-03T10:00:00Z", True)]
        path.write_text(json.dumps(before))
        self.assertEqual(run("--window").stdout.strip(), "2026-01-05T09:45:00Z")
        a, b, d = (row("cmsg_a", "done", "2026-01-05T11:00:00Z", True), row("cmsg_b", "done", "2026-01-04T10:00:00Z", True),
                   row("cmsg_d", "working", "2026-01-05T12:00:00Z"))
        for rows, listed, total, why in (
                ([a, d], 3, 4, "says 3"), ([a, b, b], 3, 4, "2 thread ids"),
                ([a, b, d], 3, 5, "listing says 5"), ([a, b, d], 3, 3, "listing says 3"),
                ([a, b, {**d, "thread_id": "x"}], 3, 4, "row 3: bad thread_id"),
                ([a, b, {**d, "state": "dnoe"}], 3, 4, "row 3: bad state"),
                ([a, b, {**d, "last_activity_at": "2026-01-05T12:00:00"}], 3, 4, "has no zone")):
            r = merge(rows, listed, total)
            self.assertNotEqual(r.returncode, 0, why)
            self.assertIn("STOP: ", r.stderr)
            self.assertIn(why, r.stderr)
            self.assertEqual(json.loads(path.read_text()), before, why)
        for change in ({"title": "T cmsg_e"}, {"state": "blocked"}, {"session_id": "cse_e"}, {"resolved": True},
                       {"last_activity_at": "2026-01-05T12:11:00Z"}):
            r = merge([a, b, d], 3, 4, [a, b, {**d, **change}])
            self.assertIn(f"STOP: the two copies differ on cmsg_d ({next(iter(change))})", r.stderr)
            self.assertEqual(json.loads(path.read_text()), before)
        r = merge([a, b, d], 3, 4, [{**a, "last_activity_at": "2026-01-05T11:01:00Z"}, b, d])
        self.assertIn("differ on cmsg_a (last_activity_at)", r.stderr)  # only a working thread's time may move
        self.assertIn("same file twice", run("--changed", str(copies[0]), str(copies[0]), "--listed", "3", "--total", "4").stderr)
        # A partial listing's total is a floor: rows short of it still stop, rows over it are written.
        r = merge([a, b, d], 3, 5, flags=["--partial"])
        self.assertIn("listing says 5", r.stderr)
        self.assertEqual(json.loads(path.read_text()), before)
        r = merge([a, b, d], 3, 3, flags=["--partial"])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("wrote 4 threads (listing total 3, partial)", r.stdout)
        self.assertEqual(json.loads(path.read_text()), [d, a, b, before[2]])
        path.write_text(json.dumps(before))
        d2 = {**d, "last_activity_at": "2026-01-05T12:04:00Z"}
        r = merge([a, b, {**d, "status": "active"}], 3, 4, [d2, b, a])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("3 changed since 2026-01-05T09:45:00Z, 1 of them new", r.stdout)
        self.assertEqual(json.loads(path.read_text()), [d2, a, b, before[2]])

    def test_dataset_docs_carry_the_repositorys_labels_and_limits(self):
        """Every file dataset is stamped with its page/datasets.json limit; only an uploaded one gets a source."""
        defined = json.loads((REPO / "dashboard" / "page" / "datasets.json").read_text())
        files = {k for k, v in defined.items() if v["source"]["kind"] == "file"}
        out = self.home / "docs"

        def run(uploads, *more):
            return subprocess.run(["bash", "-c", 'exec python3 -I "$0" "$@"', str(REFRESH / "dataset_docs.py"), "--out",
                                   str(out), "--at", "2026-01-05T12:00:00Z", json.dumps(uploads), *more],
                                  env=_env(None), capture_output=True, text=True, timeout=60, check=False)

        self.assertIn("no file dataset named nope", run({"nope": "/_blob/a"}).stderr)
        self.assertIn("not a /_blob/ url: threads", run({"threads": "https://example.com/a"}).stderr)
        self.assertIn("no dataset named nope", run({}, "--without", "nope").stderr)
        self.assertEqual(run({}, "--without", "explorer_private").returncode, 0)
        self.assertEqual({p.stem for p in out.iterdir()}, files - {"explorer_private"})
        r = run({"threads": "/_blob/abc"})
        self.assertEqual(r.returncode, 0, r.stderr)
        docs = {p.stem: json.loads(p.read_text()) for p in out.iterdir()}
        self.assertEqual(set(docs), files)
        for name, doc in docs.items():
            self.assertEqual(doc["updated"], {"at": "2026-01-05T12:00:00Z", "by": "Claude"})
            self.assertEqual(doc["staleAfterHours"], defined[name]["staleAfterHours"], name)
            self.assertEqual("source" in doc, name == "threads", name)
        self.assertEqual(docs["threads"]["source"], {"kind": "file", "name": "threads.json", "url": "/_blob/abc"})

    def test_session_cost_ledger_writes_under_dashboard_home(self):
        item = [{"thread_id": "thread-0001", "session_id": "session_abc", "cost_usd": 2.5}]
        r = run_py("append_session_costs.py", json.dumps(item), self.home)
        self.assertEqual(r.returncode, 0, r.stderr)
        row = json.loads((self.home / "inputs" / "session_costs.jsonl").read_text())
        self.assertEqual((row["session_id"], row["cost_usd"], row["source"]), ("cse_abc", 2.5, "refresh"))

    def test_collect_runs_needs_its_repo_list_in_site_json(self):
        (self.home / "config" / "site.json").write_text("{}")
        r = run_py("collect_runs.py", "[]", self.home)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("run_console_repos", r.stderr)

    def test_collect_runs_marks_the_fires_their_own_job_cancelled(self):
        repo = "example-adopter/skills-evals"
        (self.home / "config" / "site.json").write_text(json.dumps({"run_console_repos": [repo]}))
        gh = self.home / "bin" / "gh"
        gh.parent.mkdir()
        gh.write_text("""#!/usr/bin/env python3
import json, os, sys
path = sys.argv[2]
open(os.environ["CALLS"], "a").write(path + "\\n")
if path.endswith("/jobs"):
    if "/23/" in path: sys.exit(1)
    print(json.dumps({"jobs": [{"name": "end-refused", "started_at": "x", "conclusion": "cancelled" if "/21/" in path else "skipped"}]}))
elif "/workflows?" in path: print(json.dumps({"workflows": []}))
else: print(json.dumps({"workflow_runs": [{"html_url": f"https://github.com/r/actions/runs/{n}", "name": "F",
    "path": ".github/workflows/routine-eval-fire.yml", "head_branch": "main", "event": "e", "status": "completed",
    "conclusion": "cancelled", "created_at": "2099-01-01T00:00:00Z", "updated_at": "2099-01-01T00:00:00Z",
    "display_title": "T"} for n in (21, 22, 23)]}))
""".replace("\\\\n", "\\n"))
        gh.chmod(0o755)
        calls = self.home / "calls"
        env = {"PATH": f"{gh.parent}:{os.environ['PATH']}", "CALLS": str(calls)}
        for asked in (3, 2):  # a fire already known as refused is not asked for again
            calls.write_text("")
            r = run_py("collect_runs.py", "[]", self.home, env)
            self.assertEqual(r.returncode, 0, r.stderr)
            rows = json.loads((self.home / "inputs" / "run_stream.json").read_text())["workflow_runs"]
            self.assertEqual([x["html_url"][-2:] for x in rows if x.get("refused")], ["21"])
            self.assertEqual(calls.read_text().count("/jobs"), asked)

    def test_the_task_prompt_points_at_the_readme_not_at_steps(self):
        text = (REPO / "dashboard" / "tasks" / "refresh.md").read_text()
        self.assertIn('`dashboard/README.md` "Refresh"', text)
        self.assertIn("DASHBOARD_HOME", text)
        readme = (REPO / "dashboard" / "README.md").read_text()
        for name in PY_HELPERS + SH_HELPERS:
            self.assertIn(name, readme, f"README's Refresh steps never run {name}")

    def test_copy_standing_yes_reads_its_path_from_config_and_skips_without_one(self):
        with tempfile.TemporaryDirectory() as t:
            home, log = Path(t) / "home", Path(t) / "log.md"
            (home / "config").mkdir(parents=True)
            (home / "inputs").mkdir()
            log.write_text("| 2026-01-05 | T | w | l |\n")
            site = home / "config" / "site.json"
            copied = home / "inputs" / "standing_yes.md"
            # No key: skips with a line that names the key, and leaves no copy (a stale one would show old rows).
            site.write_text("{}")
            copied.write_text("stale")
            r = run_py("copy_standing_yes.py", "", home)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("SKIP", r.stdout)
            self.assertIn("standing_yes_log", r.stdout)
            self.assertFalse(copied.exists())
            # With the key: the log is copied byte for byte and the original is untouched.
            site.write_text(json.dumps({"standing_yes_log": str(log)}))
            r = run_py("copy_standing_yes.py", "", home)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(copied.read_text(), log.read_text())
            # A path that cannot be read skips and removes the copy.
            site.write_text(json.dumps({"standing_yes_log": str(Path(t) / "nope.md")}))
            r = run_py("copy_standing_yes.py", "", home)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("SKIP", r.stdout)
            self.assertFalse(copied.exists())

    def test_copy_standing_yes_stops_without_dashboard_home(self):
        r = run_py("copy_standing_yes.py", "")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("DASHBOARD_HOME", r.stderr)


if __name__ == "__main__":
    unittest.main()
