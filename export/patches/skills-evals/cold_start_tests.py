"""Tests adapted to the cold-start registry fixes (DECISIONS "Cold-start fixes
(2026-10-29)").

`cold_start_registries.py` drops the invented `example-site-platform` and
`example-site-a` registries from `harness/registries.yml`. The source's tests
use those two names as stand-ins for "a second public registry" and for the
flat and dot-dir layouts. Each site is moved to a registry the kit still
ships: `acsi-agentskills` for the public cases and `acsi-agentskills-private`
for the "override a registry by name" cases of TestIssue63. Every assertion
keeps its subject; the counts follow the new denominator.

What does not survive: the census-level checks that a flat `skills/*/SKILL.md`
and a dot-dir `.claude/skills/*/SKILL.md` registry resolve (they ran against
the two dropped registries). TestIssue63's `test_resolves_flat_skills_layout`
and `test_resolves_dotclaude_skills_layout` still run the harness's layout
resolver on both shapes, passing the layout directly.

Runs on the substituted tree. Every replacement states how many times it must
match, so a source change that moves the text fails the export.
"""

from __future__ import annotations

from pathlib import Path


def _sub(root: Path, rel: str, old: str, new: str, count: int = 1) -> None:
    path = root / rel
    text = path.read_text(encoding="utf-8")
    got = text.count(old)
    if got != count:
        raise SystemExit(f"cold_start_tests: {rel}: expected {count} occurrence(s), found {got}: {old[:70]!r}")
    path.write_text(text.replace(old, new), encoding="utf-8")


def apply(root: Path, ctx) -> None:
    # --- test/issues/test_issue_adr0012_delivery.py
    _sub(root, "test/issues/test_issue_adr0012_delivery.py",
         '        for name in ("example-site-platform", "example-site-a", "acsi-agentskills-private"):\n',
         '        for name in ("acsi-agentskills-private",):\n')

    # --- test/issues/test_issue_535_fleet_hooks.py: the same empty sibling
    # registries as test_issue_adr0012_delivery.py (acsi-kit#72)
    _sub(root, "test/issues/test_issue_535_fleet_hooks.py",
         '        self.registry_env = ",".join(f"{name}={registries / name}" for name in (\n'
         '            "example-site-platform", "example-site-a", "acsi-agentskills-private"))\n'
         '        for name in ("example-site-platform", "example-site-a", "acsi-agentskills-private"):\n',
         '        self.registry_env = ",".join(f"{name}={registries / name}" for name in (\n'
         '            "acsi-agentskills-private",))\n'
         '        for name in ("acsi-agentskills-private",):\n')

    # --- test/issues/test_issue_routine_eval_script.py: the routine reads one
    # public registry, acsi-agentskills (cold_start_registries.py drops the
    # example sites from routine_eval.py's lists too; acsi-kit#72)
    tre = "test/issues/test_issue_routine_eval_script.py"
    _sub(root, tre,
         '        for name in ("acsi-agentskills", "example-site-platform", "example-site-a"):\n',
         '        for name in ("acsi-agentskills",):\n', count=3)
    # The fixtures' context repositories are siblings the kit still clones:
    # wsl-automation stands in for the large one, repo-settings for the other
    # (skills-evals#1374), and the registry of the in-place fixture is the
    # kit's public one.
    _sub(root, tre,
         '                               "registry": "https://github.com/example-adopter/example-site-platform",\n'
         '                               "context": {"repository": "example-adopter/example-site-a",\n',
         '                               "registry": "https://github.com/example-adopter/acsi-agentskills",\n'
         '                               "context": {"repository": "example-adopter/wsl-automation",\n')
    _sub(root, tre,
         '                               "context": {"repository": "example-adopter/example-site-platform",\n',
         '                               "context": {"repository": "example-adopter/repo-settings",\n')
    _sub(root, tre,
         '    SIBLINGS = ("_agent-guidance", "acsi-agentskills", "example-site-platform", "example-site-a",\n'
         '                "acsi-agentskills-private", "wsl-automation", "repo-settings")\n',
         '    SIBLINGS = ("_agent-guidance", "acsi-agentskills",\n'
         '                "acsi-agentskills-private", "wsl-automation", "repo-settings")\n')
    _sub(root, tre,
         '    SIBLINGS = ("acsi-agentskills", "example-site-platform", "example-site-a", "acsi-agentskills-private")\n',
         '    SIBLINGS = ("acsi-agentskills", "acsi-agentskills-private")\n')
    # The in-place fixture's setup: the context repository is no registry the
    # arms read, so it is fetched once, with its history, and never detached.
    _sub(root, tre,
         '            if name == "example-site-a":\n'
         '                # Also a registry the arms read: fetched when it is detached.\n'
         '                expected.append(["-C", self.sibling(name), "fetch", "origin", "main"])\n',
         '')
    _sub(root, tre,
         '        self.assertEqual([c[2:] for c in in_large],\n'
         '                         [["fetch", "origin", "main"],\n'
         '                          ["checkout", "--quiet", "--detach", "origin/main"]])\n',
         '        self.assertEqual(in_large, [])\n')
    _sub(root, tre,
         '        # It is still a registry the arms read at a fetched origin/main.\n', 
         '        # It is no registry the arms read, so nothing touches it at all.\n')
    # A missing registry clone is noted and left out: the kit's one public
    # registry is the missing one, so no --registry flag is left. A missing
    # public sibling that is a context repository is cloned, and a failed
    # clone is noted.
    _sub(root, tre,
         '        shutil.rmtree(self.tmp / "example-site-platform")\n'
         '        self.fire(payload(fixture="evals/skill-b/deployed"), writes=False,\n'
         '                  fail=lambda argv: argv[1] == "clone")\n'
         '        touched = {Path(call[1]).name for call in self.git_calls() if call[0] == "-C"}\n'
         '        self.assertNotIn("wsl-automation", touched)\n'
         '        self.assertNotIn("example-site-platform", touched)\n'
         '        self.assertEqual([self.eval_argv()[i + 1] for i, a in enumerate(self.eval_argv())\n'
         '                          if a == "--registry"],\n'
         '                         [f"acsi-agentskills={self.sibling(\'acsi-agentskills\')}",\n'
         '                          f"example-site-a={self.sibling(\'example-site-a\')}"])\n'
         '        self.assertIn("note: registry clone example-site-platform is not checked out", self.report)\n'
         '        self.assertIn("note: public clone example-site-platform failed (git exit 1)", self.report)\n',
         '        shutil.rmtree(self.tmp / "acsi-agentskills")\n'
         '        self.fire(payload(fixture="evals/skill-b/deployed"), writes=False,\n'
         '                  fail=lambda argv: argv[1] == "clone")\n'
         '        touched = {Path(call[1]).name for call in self.git_calls() if call[0] == "-C"}\n'
         '        self.assertNotIn("wsl-automation", touched)\n'
         '        self.assertNotIn("acsi-agentskills", touched)\n'
         '        self.assertEqual([self.eval_argv()[i + 1] for i, a in enumerate(self.eval_argv())\n'
         '                          if a == "--registry"], [])\n'
         '        self.assertIn("note: registry clone acsi-agentskills is not checked out", self.report)\n'
         '        self.assertIn("note: public clone wsl-automation failed (git exit 1)", self.report)\n')
    _sub(root, tre,
         '        shutil.rmtree(self.tmp / "example-site-platform")\n'
         '        shutil.rmtree(self.tmp / "acsi-agentskills-private")\n',
         '        shutil.rmtree(self.tmp / "wsl-automation")\n'
         '        shutil.rmtree(self.tmp / "acsi-agentskills-private")\n')
    _sub(root, tre,
         '                                   "https://github.com/example-adopter/example-site-platform",\n'
         '                                   self.sibling("example-site-platform")]])\n'
         '        self.assertIn(f"example-site-platform={self.sibling(\'example-site-platform\')}", self.eval_argv())\n',
         '                                   "https://github.com/example-adopter/wsl-automation",\n'
         '                                   self.sibling("wsl-automation")]])\n'
         '        self.assertIn(f"acsi-agentskills={self.sibling(\'acsi-agentskills\')}", self.eval_argv())\n')
    _sub(root, tre,
         '    def test_the_clone_allowlist_is_the_four_public_read_only_siblings(self):\n'
         '        self.assertEqual(set(routine_eval.PUBLIC_SIBLING_URLS),\n'
         '                         {"example-site-platform", "example-site-a", "wsl-automation", "repo-settings"})\n',
         '    def test_the_clone_allowlist_is_the_two_public_read_only_siblings(self):\n'
         '        self.assertEqual(set(routine_eval.PUBLIC_SIBLING_URLS),\n'
         '                         {"wsl-automation", "repo-settings"})\n')
    # A bare fire fetches each registry clone once: one, not three.
    _sub(root, tre,
         '                  writes=False, shallow={"example-site-a"})\n'
         '        calls = self.git_calls()\n'
         '        self.assertFalse([c for c in calls if "--unshallow" in c or "rev-parse" in c])\n'
         '        self.assertEqual(len([c for c in calls if c[2:] == ["fetch", "origin", "main"]]), 3)\n',
         '                  writes=False, shallow={"wsl-automation"})\n'
         '        calls = self.git_calls()\n'
         '        self.assertFalse([c for c in calls if "--unshallow" in c or "rev-parse" in c])\n'
         '        self.assertEqual(len([c for c in calls if c[2:] == ["fetch", "origin", "main"]]), 1)\n')

    # Two models fetch and detach the one registry once: 2 git calls, not 6.
    _sub(root, tre,
         '        self.assertEqual(len(self.git_calls()), 6)\n',
         '        self.assertEqual(len(self.git_calls()), 2)\n')

    # The remaining names are the context repositories of the fixtures above.
    t = (root / tre).read_text(encoding="utf-8")
    t = t.replace("example-site-a", "wsl-automation").replace("example-site-platform", "repo-settings")
    (root / tre).write_text(t, encoding="utf-8")

    # --- test/issues/test_issue_eval_scope.py: eval-scope.yml checks out the
    # one public registry the kit lists (acsi-kit#72)
    tes = "test/issues/test_issue_eval_scope.py"
    _sub(root, tes,
         '    def test_the_removed_rule_sees_all_three_public_registries(self):\n',
         '    def test_the_removed_rule_sees_every_public_registry(self):\n')
    _sub(root, tes,
         '        for name in ("acsi-agentskills", "example-site-platform", "example-site-a"):\n'
         '            self.assertIn(f"example-adopter/{name}", repos)\n',
         '        public = [r["name"] for r in yaml.safe_load(\n'
         '            (ROOT / "harness/registries.yml").read_text())["registries"] if not r["private"]]\n'
         '        self.assertEqual(public, ["acsi-agentskills"])\n'
         '        for name in public:\n'
         '            self.assertIn(f"example-adopter/{name}", repos)\n')
    _sub(root, tes,
         '        for name, path in (("acsi-agentskills", "registry-agentskills"), ("example-site-platform", "registry-cms"),\n'
         '                           ("example-site-a", "registry-site")):\n',
         '        for name, path in (("acsi-agentskills", "registry-agentskills"),):\n')

    # --- test/issues/test_issue_60.py: one public registry, so 5 public gaps
    t60 = "test/issues/test_issue_60.py"
    _sub(root, t60, "        self.assertEqual(len(gaps.public_gaps(census)), 7)\n",
         "        self.assertEqual(len(gaps.public_gaps(census)), 5)\n")
    _sub(root, t60, "            self.assertEqual(len(gaps.public_gaps(out)), 7)\n",
         "            self.assertEqual(len(gaps.public_gaps(out)), 5)\n")
    _sub(root, t60,
         "    def test_pr_only_resumes_and_unproven_issue_only_is_ignored(self):\n"
         "        census, sources = world(public_gaps=2)\n",
         "    def test_pr_only_resumes_and_unproven_issue_only_is_ignored(self):\n"
         "        census, sources = world(public_gaps=3)\n")
    _sub(root, t60, "        self.assertEqual(len(checkouts), 6)\n",
         "        self.assertEqual(len(checkouts), 4)\n")

    # --- test/issues/test_issue_64.py: a two-registry census
    t64 = "test/issues/test_issue_64.py"
    _sub(root, t64,
         '        self.add_skill("example-site-platform", "cms-covered")\n'
         '        self.add_skill("example-site-platform", "cms-gap")\n'
         '        self.add_skill("example-site-a", "site-skill")\n',
         '        self.add_skill("acsi-agentskills", "zeta", "plug-b")\n'
         '        self.add_skill("acsi-agentskills", "eta", "plug-b")\n')
    _sub(root, t64,
         '        self.add_fixture("cms-covered", "cms-covered", "example-site-platform")\n',
         '        self.add_fixture("zeta", "zeta", "acsi-agentskills")\n')
    _sub(root, t64,
         '        self.skip("example-site-platform", "cms-gap")\n'
         '        self.skip("example-site-a", "site-skill")\n',
         '        self.skip("acsi-agentskills", "eta")\n')
    _sub(root, t64,
         '             "epsilon": ("gap", 0, "plug-b")})\n',
         '             "epsilon": ("gap", 0, "plug-b"),\n'
         '             "zeta": ("covered", 1, "plug-b"),\n'
         '             "eta": ("gap", 0, "plug-b")})\n')
    _sub(root, t64,
         '        # flat and dot-dir layouts resolve too, with no bundle\n'
         '        cms = rows(doc, "example-site-platform")\n'
         '        self.assertEqual(cms["cms-covered"]["status"], "covered")\n'
         '        self.assertEqual(cms["cms-gap"]["status"], "gap")\n'
         '        self.assertIsNone(cms["cms-gap"]["bundle"])\n'
         '        self.assertEqual(rows(doc, "example-site-a")["site-skill"]["status"], "gap")\n',
         '')
    _sub(root, t64,
         '                         {"total": 5, "covered": 2, "skipped": 1, "gap": 2})\n'
         '        self.assertEqual(doc["totals"],\n'
         '                         {"total": 10, "covered": 4, "skipped": 1, "gap": 5})\n',
         '                         {"total": 7, "covered": 3, "skipped": 1, "gap": 3})\n'
         '        self.assertEqual(doc["totals"],\n'
         '                         {"total": 9, "covered": 4, "skipped": 1, "gap": 4})\n')
    _sub(root, t64,
         '        # same skill name in a different registry must not cover cms-gap\'s\n',
         '        # same skill name in a different registry must not cover eta\'s\n')
    _sub(root, t64,
         '        w.add_fixture("cms-gap", "cms-gap", "acsi-agentskills")  # wrong registry\n',
         '        w.add_fixture("eta-elsewhere", "eta", PRIVATE)  # wrong registry\n')
    _sub(root, t64,
         '        self.assertEqual(rows(doc, "example-site-platform")["cms-gap"]["status"], "gap")\n',
         '        self.assertEqual(rows(doc, "acsi-agentskills")["eta"]["status"], "gap")\n')
    _sub(root, t64, '        self.assertIn("| acsi-agentskills | 5 | 2 | 1 | 2 |", md)\n',
         '        self.assertIn("| acsi-agentskills | 7 | 3 | 1 | 3 |", md)\n')
    _sub(root, t64, '        self.assertIn("| **Total** | 10 | 4 | 1 | 5 |", md)\n',
         '        self.assertIn("| **Total** | 9 | 4 | 1 | 4 |", md)\n')
    _sub(root, t64,
         '        self.assert_refused(World(self).run(omit=("example-site-a",)),\n'
         '                            "has no --registry example-site-a=PATH")\n',
         '        self.assert_refused(World(self).run(omit=("acsi-agentskills",)),\n'
         '                            "has no --registry acsi-agentskills=PATH")\n')
    _sub(root, t64,
         '                         {"total": 10, "covered": 4, "skipped": 1, "gap": 5})\n'
         '        self.assertEqual(report["fixture_readiness"],\n',
         '                         {"total": 9, "covered": 4, "skipped": 1, "gap": 4})\n'
         '        self.assertEqual(report["fixture_readiness"],\n')
    _sub(root, t64, "        self.assertEqual(len(checkouts), 5)\n",
         "        self.assertEqual(len(checkouts), 3)\n")
    _sub(root, t64, '"4 covered · 1 skipped · 5 gap · 2026-10-08"',
         '"4 covered · 1 skipped · 4 gap · 2026-10-08"')
    # What is left names the one invented public registry that remains in use
    # as a stand-in; the public registry that stays is acsi-agentskills.
    t = (root / t64).read_text(encoding="utf-8")
    t = t.replace("example-site-platform", "acsi-agentskills").replace("cms-gap", "eta")
    (root / t64).write_text(t, encoding="utf-8")

    # --- test/run_tests.py: TestIssue63 and its review rounds
    rt = "test/run_tests.py"
    _sub(root, rt,
         "    plugins/*/skills/*/SKILL.md — example-site-platform's flat skills/*/SKILL.md and\n"
         "    example-site-a's .claude/skills/*/SKILL.md must resolve too, and an\n",
         "    plugins/*/skills/*/SKILL.md — a flat skills/*/SKILL.md and a\n"
         "    .claude/skills/*/SKILL.md layout must resolve too, and an\n")
    _sub(root, rt,
         "        # example-site-platform-shaped: skills/<skill>/SKILL.md. Two skills present —\n",
         "        # flat-shaped: skills/<skill>/SKILL.md. Two skills present —\n")
    _sub(root, rt,
         "        # example-site-a-shaped: .claude/skills/<skill>/SKILL.md. Two skills\n",
         "        # dot-dir-shaped: .claude/skills/<skill>/SKILL.md. Two skills\n")
    _sub(root, rt,
         '            registry = self._fake_registry(tmp, "skills/some-skill/SKILL.md")\n'
         '            registries = run_eval.resolve_registries(\n'
         '                [f"example-site-platform={registry}"], None, REPO_ROOT)\n'
         '            entry = run_eval.registry_for_url(\n'
         '                registries, "https://github.com/example-adopter/example-site-platform")\n'
         '            self.assertEqual(entry["path"], registry)\n'
         '            self.assertEqual(entry["layout"], "skills/*/SKILL.md")\n',
         '            registry = self._fake_registry(\n'
         '                tmp, "plugins/a-bundle/skills/some-skill/SKILL.md")\n'
         '            registries = run_eval.resolve_registries(\n'
         '                [f"acsi-agentskills-private={registry}"], None, REPO_ROOT)\n'
         '            entry = run_eval.registry_for_url(\n'
         '                registries, "https://github.com/example-adopter/acsi-agentskills-private")\n'
         '            self.assertEqual(entry["path"], registry)\n'
         '            self.assertEqual(entry["layout"], "plugins/*/skills/*/SKILL.md")\n')
    _sub(root, rt,
         '            registry = self._fake_registry(tmp, ".claude/skills/some-skill/SKILL.md")\n'
         '            env_value = f"example-site-a={registry}"\n'
         '            registries = run_eval.resolve_registries(None, env_value, REPO_ROOT)\n'
         '            entry = run_eval.registry_for_url(\n'
         '                registries, "https://github.com/example-adopter/example-site-a")\n',
         '            registry = self._fake_registry(\n'
         '                tmp, "plugins/a-bundle/skills/some-skill/SKILL.md")\n'
         '            env_value = f"acsi-agentskills-private={registry}"\n'
         '            registries = run_eval.resolve_registries(None, env_value, REPO_ROOT)\n'
         '            entry = run_eval.registry_for_url(\n'
         '                registries, "https://github.com/example-adopter/acsi-agentskills-private")\n')
    _sub(root, rt,
         '        entry = registries["example-site-platform"]\n'
         '        self.assertEqual(entry["source"], "sibling default")\n',
         '        entry = registries["acsi-agentskills-private"]\n'
         '        self.assertEqual(entry["source"], "sibling default")\n')
    _sub(root, rt,
         '(REPO_ROOT.parent / "example-site-platform").resolve())',
         '(REPO_ROOT.parent / "acsi-agentskills-private").resolve())')
    _sub(root, rt,
         '                None, "example-site-platform=/a,example-site-platform=/b", REPO_ROOT)\n'
         '        self.assertIn("example-site-platform", str(ctx.exception))\n',
         '                None, "acsi-agentskills-private=/a,acsi-agentskills-private=/b", REPO_ROOT)\n'
         '        self.assertIn("acsi-agentskills-private", str(ctx.exception))\n')
    _sub(root, rt,
         '        for name in ("acsi-agentskills", "example-site-platform", "example-site-a"):\n',
         '        for name in ("acsi-agentskills", "acsi-agentskills-private"):\n')
    _sub(root, rt,
         '            [f"example-site-platform={bad_path}"], None, REPO_ROOT)\n',
         '            [f"acsi-agentskills-private={bad_path}"], None, REPO_ROOT)\n')
    _sub(root, rt,
         '        msg = str(ctx.exception)\n'
         '        self.assertIn("example-site-platform", msg)\n'
         '        self.assertIn("--registry flag", msg)\n',
         '        msg = str(ctx.exception)\n'
         '        self.assertIn("acsi-agentskills-private", msg)\n'
         '        self.assertIn("--registry flag", msg)\n')
    _sub(root, rt,
         '            ["example-site-platform=../example-site-platform"], None, REPO_ROOT)\n'
         '        self.assertTrue(registries["example-site-platform"]["path"].is_absolute())\n',
         '            ["acsi-agentskills-private=../acsi-agentskills-private"], None, REPO_ROOT)\n'
         '        self.assertTrue(registries["acsi-agentskills-private"]["path"].is_absolute())\n')
    _sub(root, rt,
         '        self.assertEqual(names, {"acsi-agentskills", "example-site-platform", "example-site-a",\n'
         '                                 "acsi-agentskills-private"})\n',
         '        self.assertEqual(names, {"acsi-agentskills", "acsi-agentskills-private"})\n')
    _sub(root, rt,
         '                ["example-site-platform=/a", "example-site-platform=/b"], None, REPO_ROOT)\n'
         '        self.assertIn("example-site-platform", str(ctx.exception))\n',
         '                ["acsi-agentskills-private=/a", "acsi-agentskills-private=/b"], None, REPO_ROOT)\n'
         '        self.assertIn("acsi-agentskills-private", str(ctx.exception))\n')

    # --- test/issues/test_issue_70_retire.py: "another registry" is the private one
    t70 = "test/issues/test_issue_70_retire.py"
    _sub(root, t70,
         '                                 f"example-site-platform={self.make_flat(self.tmp / \'c\')}"],\n',
         '                                 f"acsi-agentskills-private={make_registry(self.tmp / \'c\', skills=((PLUGIN, SKILL),))}"],\n')
    _sub(root, t70,
         'registries=[f"example-site-platform={self.make_flat(self.tmp / \'e\')}"])',
         'registries=[f"acsi-agentskills-private={self.make_flat(self.tmp / \'e\')}"])')

    # --- explorer-data.yml loses both example-site checkouts and their flags
    # (cold_start_registries.py, acsi-kit#72)
    _sub(root, "test/issues/test_issue_562_loaded_copies.py",
         '        for name, path in (("acsi-agentskills", "registry-agentskills"),\n'
         '                           ("example-site-platform", "registry-cms"), ("example-site-a", "registry-site")):\n',
         '        for name, path in (("acsi-agentskills", "registry-agentskills"),):\n')
    hx = "test/issues/test_issue_544_545_health_alerts.py"
    _sub(root, hx,
         '        self.assertEqual(checkouts["registry-site"].get("filter"), "blob:none")\n', "")
    _sub(root, hx,
         '            "example-adopter/example-site-platform": "registry-cms",\n'
         '            "example-adopter/example-site-a": "registry-site",\n', "")
