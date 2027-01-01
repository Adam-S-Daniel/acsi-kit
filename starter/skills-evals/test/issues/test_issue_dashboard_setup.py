"""dashboard/setup.yml, setup_status.py and refresh/setup_probe.py: the Setup tab's data.

Invented readings only; no network (the probe's `gh` is a stub class).
"""
from __future__ import annotations

import base64
import importlib.util
import os
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "dashboard"))
sys.path.insert(0, str(REPO / "scripts"))
import on_demand  # noqa: E402
import setup_status as st  # noqa: E402

spec = importlib.util.spec_from_file_location("setup_probe", REPO / "dashboard" / "refresh" / "setup_probe.py")
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)

NOW = datetime(2026, 1, 6, 13, 0, tzinfo=timezone.utc)
AT = "2026-01-06T12:00:00Z"
APP = {"what": "App", "app": {"name": "a", "repo": "r", "names": ["variable:ID", "secret:KEY"]},
       "proof": {"workflow": "w.yml", "step": "Mint"}}
KEYS = st.piece_keys(APP)


def reading(state: str, at: str = AT, **extra: Any) -> dict[str, Any]:
    return {"state": state, "detail": "d", "at": at, **extra}


def judge(piece: dict[str, Any], readings: dict[str, Any], **ctx: Any) -> dict[str, Any]:
    return st._piece(piece, readings, {"now": NOW, "site": {}, "tasks": [], "tasks_read": True, "sources": [], **ctx})


class Manifest(unittest.TestCase):
    def test_every_component_is_complete_and_points_at_components_that_exist(self) -> None:
        doc = st.manifest()
        parts = st.components(doc)
        ids = [c["id"] for c in parts]
        self.assertEqual(len(ids), len(set(ids)))
        for c in parts:
            self.assertTrue(c["title"] and c["what"] and c["pieces"] and "#" in c["guide"], c["id"])
            self.assertLessEqual(set(c.get("needs") or []), set(ids), c["id"])
            self.assertTrue(any(not p.get("optional") for p in c["pieces"]), c["id"])
            for p in c["pieces"]:
                st.check_of(p)
                self.assertTrue(st.where(p))
        self.assertTrue(st.reads(doc))

    def test_a_text_per_mode_covers_every_eval_mode(self) -> None:
        for c in st.components(st.manifest()):
            if isinstance(c["what"], dict):
                self.assertEqual(set(c["what"]), set(on_demand.MODES), c["id"])

    def test_an_optional_component_is_never_needed_by_a_required_one(self) -> None:
        parts = {c["id"]: c for c in st.components(st.manifest())}
        for c in parts.values():
            if not c.get("optional"):
                self.assertFalse([n for n in c.get("needs") or [] if parts[n].get("optional")], c["id"])

    def test_this_repositorys_own_files_and_steps_are_named_right(self) -> None:
        for c in st.components(st.manifest()):
            for p in c["pieces"]:
                spec_ = p[st.check_of(p)]
                if not isinstance(spec_, dict):
                    continue
                flows = [(p.get("proof") or {}).get("workflow"), spec_.get("name") if "workflow" in p else None]
                if spec_.get("repo") == "skills-evals":
                    for w in filter(None, flows):
                        self.assertTrue((REPO / ".github" / "workflows" / w).is_file(), w)
                    if p.get("proof"):
                        text = (REPO / ".github" / "workflows" / p["proof"]["workflow"]).read_text()
                        self.assertIn("name: " + p["proof"]["step"], text)
                if "switch" in p:
                    self.assertIn(st._piece(p, {}, {"now": NOW})["state"], ("in", "off"))


class Judging(unittest.TestCase):
    def test_the_page_follows_the_eval_mode(self) -> None:
        routines = [{"name": "Scope review", "only_in_mode": "continuous", "source": {"kind": "trigger", "id": "t"}}]
        said = {}
        for mode in ("on-demand", "continuous"):
            rows = {r["id"]: r for r in st.rows(st.manifest(), {}, now=NOW, site={}, routines=routines, run_watch={},
                                                triggers={"t": {"enabled": True}}, sources=[], mode=mode)}
            said[mode] = (rows["loop"]["what"], rows["own-tasks"]["pieces"][0]["why"])
        self.assertIn("only after you ask", said["on-demand"][0])
        self.assertNotIn("ask for", said["continuous"][0])
        self.assertIn("switched off", said["on-demand"][1])
        self.assertIsNone(said["continuous"][1])
        self.assertIn(st.eval_mode(), said)

    def test_what_nothing_could_read_is_unknown_never_missing(self) -> None:
        doc = st.manifest()
        rows = st.rows(doc, {}, now=NOW, site={}, routines=[], triggers={}, run_watch={}, sources=[], mode="on-demand")
        github = [p for r in rows for p in r["pieces"] if p["kind"] not in ("usage", "config", "switch")]
        self.assertEqual({p["state"] for p in github}, {"unknown"})

    def test_an_app_needs_proof_that_it_works(self) -> None:
        names = {k: reading("in") for k in KEYS[:2]}
        self.assertEqual(judge(APP, names)["state"], "unknown")
        self.assertEqual(judge(APP, {KEYS[2]: reading("in")})["state"], "in")
        self.assertEqual(judge(APP, {**names, KEYS[2]: reading("failing")})["state"], "failing")

    def test_the_newer_of_a_missing_name_and_a_working_run_wins(self) -> None:
        for gone_at, ran_at, want in ((AT, "2026-01-05T00:00:00Z", "missing"), ("2026-01-05T00:00:00Z", AT, "in")):
            got = judge(APP, {KEYS[0]: reading("missing", gone_at), KEYS[2]: reading("in", ran_at)})
            self.assertEqual(got["state"], want)

    def test_an_old_reading_stops_counting(self) -> None:
        piece = {"what": "b", "branch": {"repo": "r", "name": "b"}}
        key = st.piece_keys(piece)[0]
        self.assertEqual(judge(piece, {key: reading("in")})["state"], "in")
        self.assertEqual(judge(piece, {key: reading("in", "2025-06-01T00:00:00Z")})["state"], "unknown")

    def test_tasks_and_counts(self) -> None:
        routines = [{"name": "Fleet worker", "source": {"kind": "trigger", "id": "t1"}},
                    {"name": "My report", "source": {"kind": "trigger", "id": "t2"}},
                    {"name": "Gone", "retired": True, "source": {"kind": "trigger", "id": "t3"}}]
        triggers = {"t1": {"enabled": True, "last_run": {"status": "ROUTINE_RUN_STATUS_FAILED", "fired_at": AT}},
                    "t2": {"enabled": True, "last_run": None}}
        watch = {"tasks": [{"trigger_id": "t4", "name": "the prompt-audit sweep", "enabled": False}]}
        tasks = st.tasks_of(routines, triggers, watch)
        self.assertEqual(st._task("Fleet worker", tasks, True)["state"], "failing")
        self.assertEqual(st._task("Prompt audit", tasks, True)["state"], "off")
        self.assertEqual(st._task("Loop worker", tasks, True)["state"], "missing")
        rows = st.rows(st.manifest(), {}, now=NOW, site={}, routines=routines, triggers=triggers, run_watch=watch, sources=[], mode="on-demand")
        own = next(r for r in rows if r["id"] == "own-tasks")
        self.assertEqual([p["what"] for p in own["pieces"]], ["My report"])
        src = [{"surface": "cloud", "scope": "s", "to": "2026-01-01T00:00:00Z"}]
        spec_ = {"surface": "cloud", "scope": "s", "within_days": 2}
        self.assertEqual(st._usage(spec_, src, NOW)["state"], "failing")
        self.assertEqual(st._usage({**spec_, "within_days": 9}, src, NOW)["state"], "in")

    def test_roll_up(self) -> None:
        for states, optional, want in ((["in", "in"], False, "in"), (["in", "missing"], True, "part"), (["missing", "missing"], True, "none"),
                                       (["missing", "unknown"], False, "missing"), (["in", "unknown"], False, "unknown"),
                                       (["in", "off"], False, "off"), (["in", "failing"], False, "failing")):
            self.assertEqual(st.roll_up([{"state": s, "optional": False} for s in states], optional), want, states)
        self.assertEqual(st.roll_up([{"state": "in", "optional": False}, {"state": "missing", "optional": True}], False), "in")


class FakeGithub(probe.Github):
    def __init__(self, answers: dict[str, Any]) -> None:
        super().__init__("example-owner")
        self.answers = answers

    def _read(self, path: str) -> Any:
        return self.answers.get(path.removeprefix("repos/example-owner/").split("?")[0])


class Probe(unittest.TestCase):
    HERE = {"r": {"default_branch": "main"}}

    def one(self, key: str, answers: dict[str, Any], old: dict[str, Any] | None = None) -> tuple[Any, list[str]]:
        out, refused = probe.probe(FakeGithub({**self.HERE, **answers}), [key], {key: old} if old else {}, AT)
        return out.get(key), refused

    def test_a_refused_read_keeps_the_last_answer_and_its_time(self) -> None:
        key = "secret|r||KEY|"
        no = {"r/actions/secrets": probe.Refused("HTTP 403")}
        self.assertEqual(self.one(key, no), (None, [key]))
        old = reading("in", "2026-01-01T00:00:00Z")
        self.assertEqual(self.one(key, no, old), (old, [key]))

    def test_missing_needs_a_readable_repository(self) -> None:
        self.assertEqual(self.one("file|r|a.md", {})[0]["state"], "missing")
        self.assertEqual(self.one("file|r|a.md", {"r": probe.Refused("HTTP 403")}), (None, ["file|r|a.md"]))

    def test_names_are_kept_and_values_are_not(self) -> None:
        listed = {"r/actions/variables": {"total_count": 2, "variables": [{"name": "A", "value": "none"}, {"name": "B", "value": "example-value"}]}}
        self.assertEqual(self.one("variable|r||A|", listed)[0]["state"], "off")
        got = self.one("variable|r||B|", listed)[0]
        self.assertEqual(got["state"], "in")
        self.assertNotIn("example-value", str(got))

    def test_a_name_its_workflow_never_asks_for_is_not_missing(self) -> None:
        def flow(text: str) -> dict[str, Any]:
            return {"r/contents/.github/workflows/w.yml": {"content": base64.b64encode(text.encode()).decode()},
                    "r/actions/variables": {"total_count": 0, "variables": []}}
        self.assertEqual(self.one("variable|r||ID|w.yml", flow("uses vars.ID"))[0]["state"], "missing")
        self.assertEqual(self.one("variable|r||ID|w.yml", flow("id: 5"))[0]["state"], "in")

    def test_a_step_is_judged_by_the_newest_run_that_reached_it(self) -> None:
        runs = [{"id": i, "created_at": f"2026-01-0{i}T00:00:00Z", "html_url": "u", "event": "schedule", "conclusion": "success"} for i in (3, 2, 1)]
        def jobs(end: str) -> dict[str, Any]:
            return {"jobs": [{"name": "fire (x)", "steps": [{"name": "Mint a token", "conclusion": end}]}]}
        answers = {"r/actions/workflows/w.yml/runs": {"workflow_runs": runs}, "r/actions/runs/3/jobs": jobs("skipped"),
                   "r/actions/runs/2/jobs": jobs("failure"), "r/actions/runs/1/jobs": jobs("success")}
        key = "step|r|w.yml|fire|Mint"
        got = self.one(key, answers)[0]
        self.assertEqual((got["state"], got["at"]), ("failing", "2026-01-02T00:00:00Z"))
        old = reading("in", "2026-01-02T00:00:00Z")
        self.assertEqual(self.one(key, answers, old)[0], old, "nothing newer reached the step")

    def test_it_stops_without_a_place_to_write(self) -> None:
        with mock.patch.dict("os.environ"), self.assertRaisesRegex(SystemExit, "DASHBOARD_HOME"):
            os.environ.pop("DASHBOARD_HOME", None)
            probe.main([])

    def test_merge_takes_the_newer_answer_and_drops_old_keys(self) -> None:
        a, b = reading("in", "2026-01-01T00:00:00Z"), reading("missing", AT)
        self.assertEqual(probe.merge({"k": a, "gone": a}, {"k": b}, ["k"]), {"k": b})
        self.assertEqual(probe.merge({"k": b}, {"k": a}, ["k"]), {"k": b})


if __name__ == "__main__":
    unittest.main()
