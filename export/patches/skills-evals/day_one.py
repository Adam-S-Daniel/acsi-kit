"""What a brand-new account would be told is broken (DECISIONS "A first day, run end to end").

export/tests/test_day_one.py runs the shipped workflows' steps on a new
account's state. Once they ran, the first explorer build would have opened two
issues about things that are not wrong:

1. The front page has no story, because the kit ships no `explorer/tour.yml`.
   A cross-check may now name a file it needs, and is left out without it.
2. Three skills "may be older than shown": `evals/agent-made-origins.yml`
   traced them past the source owner's own copies, and an adopter's history has
   other commits. The adopter's file starts with no row.

The page those steps built then told the source owner's story as the new
user's (DECISIONS "A new user's explorer shows only their own history"):

3. "Latest changes" listed four skills the source owner removed, from the
   change log the registry ships. A removal now counts only where the
   registry's own history ever held the skill.
4. "0 help, of 4 evaluated", when nothing had run. It now counts skills with a
   run or a verdict, and says so when there is none.
5. The dashboard said "Log not found" and "All 1 from the last 7 days" to
   someone who never named a standing-yes log. It says "Nothing logged yet";
   a log that is named and cannot be read is still "not found".
6. The front page explained how to read a chart that was not there. It says
   nothing has been evaluated yet.
7. A workflow row with no cron was "Late" the moment it was added. It is "Not
   run yet" until twice its interval has passed since it was added.

Runs on the substituted tree, and fails the export when a text it edits moves.
"""

from __future__ import annotations

import re
from pathlib import Path


def _sub(root: Path, rel: str, old: str, new: str) -> None:
    path = root / rel
    text = path.read_text(encoding="utf-8")
    if text.count(old) != 1:
        raise SystemExit(f"day_one: {rel}: expected 1 occurrence, found {text.count(old)}: {old[:70]!r}")
    path.write_text(text.replace(old, new), encoding="utf-8")


def apply(root: Path, ctx) -> None:
    _sub(root, "evals/cross-checks.yml",
         "    since: 2027-01-01\n    relation: subset\n    left:\n      # With no story left the document",
         "    since: 2027-01-01\n    # Left out of a run until this file exists.\n    needs_file: explorer/tour.yml\n"
         "    relation: subset\n    left:\n      # With no story left the document")
    _sub(root, "scripts/cross_checks.py",
         "        checks = load_checks(args.checks)\n",
         "        checks = [c for c in load_checks(args.checks)\n"
         "                  if \"needs_file\" not in c or Path(c[\"needs_file\"]).is_file()]\n")

    rel = "evals/agent-made-origins.yml"
    path = root / rel
    text, n = re.subn(r"^floors:\n.*?(?=^# Looked at and new)",
                      "# None yet: add a row when a skill of yours began somewhere else.\nskills: []\n\n",
                      path.read_text(encoding="utf-8"), flags=re.M | re.S)
    text, m = re.subn(r"# Each row was traced by hand on 2026-12-03 past", "# Each row is traced by hand past", text)
    if (n, m) != (1, 1):
        raise SystemExit(f"day_one: {rel}: its rows or its comment moved")
    path.write_text(text, encoding="utf-8")
    _sub(root, "test/issues/test_issue_agent_made.py",
         "        rows = agent_made.load_traced()\n        self.assertTrue(rows)\n",
         "        rows = agent_made.load_traced()  # empty until you trace one\n")

    _sub(root, "scripts/explorer_data.py",
         "def removed_skills(registries: dict | None) -> list:\n",
         "def _skills_ever_held(root: Path) -> set | None:\n"
         "    \"\"\"Every skill name a registry checkout's history ever had. None when git cannot\n"
         "    say (no repository, or a shallow clone), and then every entry counts.\"\"\"\n"
         "    def git(*args: str) -> str | None:\n"
         "        done = subprocess.run([\"git\", \"-c\", \"core.hooksPath=/dev/null\", \"-C\", str(root), *args],\n"
         "                              stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)\n"
         "        return done.stdout if done.returncode == 0 else None\n"
         "    if (git(\"rev-parse\", \"--is-shallow-repository\") or \"\").strip() != \"false\":\n"
         "        return None\n"
         "    paths = git(\"log\", \"--format=\", \"--name-only\", \"--no-renames\", \"--\", \"*/SKILL.md\")\n"
         "    return None if paths is None else {Path(p).parent.name for p in paths.splitlines() if p}\n\n\n"
         "def removed_skills(registries: dict | None) -> list:\n")
    _sub(root, "scripts/explorer_data.py",
         "    button restores it. A registry without a checkout or that file adds\n    nothing.\"\"\"\n",
         "    button restores it. A registry without a checkout or that file adds\n    nothing. Nor does an entry for a skill "
         "this registry never held: the log\n    came with the kit's own history.\"\"\"\n")
    _sub(root, "scripts/explorer_data.py",
         "        name_of_repo = repo[\"repo\"].split(\"/\", 1)[-1]\n        out += [{",
         "        held = _skills_ever_held(Path(root))\n"
         "        name_of_repo = repo[\"repo\"].split(\"/\", 1)[-1]\n        out += [{")
    _sub(root, "scripts/explorer_data.py",
         "                for m in REMOVED_SKILL_RE.finditer(text)]\n",
         "                for m in REMOVED_SKILL_RE.finditer(text) if held is None or m.group(3) in held]\n")

    rel = "explorer/src/views/summary.js"
    _sub(root, rel, "  const all = Array.isArray(doc.skills)",
         "  const evaluated = tested.filter((s) => s.pooled.all.n > 0 || s.raw.verdict);\n  const all = Array.isArray(doc.skills)")
    _sub(root, rel, "      value: fmtCount(tested.filter((s) => s.chip === 'helps').length),\n",
         "      value: evaluated.length ? fmtCount(evaluated.filter((s) => s.chip === 'helps').length) : STRINGS.noValue,\n")
    _sub(root, rel, "STRINGS.skillsHelpLine(tested.length)",
         "evaluated.length ? STRINGS.skillsHelpLine(evaluated.length) : STRINGS.skillsNone")
    _sub(root, "explorer/src/core/strings.js", "  skillsOf: (n) =>", "  skillsNone: 'None evaluated yet.',\n  skillsOf: (n) =>")

    _sub(root, "dashboard/build.py",
         "if os.path.isfile(log) else None, now)\n",
         "if os.path.isfile(log) else None, now)\n"
         "    if not site.get(\"standing_yes_log\") and not os.path.isfile(log):\n"
         "        out[\"standing_yes\"][0][\"what\"] = \"Nothing logged yet\"  # none was ever named, so none is lost\n")
    _sub(root, "explorer/src/private/views.js",
         "    h('p', { class: 'more' }, link(hashFor('activity'), P.syAll(own.length)))] : null)));",
         "    own.some((r) => r.date) ? h('p', { class: 'more' }, link(hashFor('activity'), P.syAll(own.length))) : null] : null)));")
    _sub(root, "explorer/test/suite.js",
         "  eq(all.attrs.href, '#/activity');\n",
         "  eq(all.attrs.href, '#/activity');\n"
         "  const none = words(page('#/needs', { standing_yes: okData([{ id: 'missing', date: null, thread: null, what: 'Nothing logged yet', links: [] }]) }));\n"
         "  ok(none.includes('Nothing logged yet') && !none.includes(P.syAll(1)), 'a row that says there is none is not counted');\n")

    _sub(root, "explorer/src/views/front.js",
         "[h('p', { class: 'note' }, STRINGS.fieldNote, it ? STRINGS.story.marked : null), gainField(sets, it)]",
         "sets.some((x) => x.rows.length) ? [h('p', { class: 'note' }, STRINGS.fieldNote, it ? STRINGS.story.marked : null), gainField(sets, it)]\n"
         "      : h('p', null, STRINGS.noCards)")
    _sub(root, "dashboard/build.py",
         "            # is past, or it expects runs and none is scheduled), else \"Not run yet\".\n",
         "            # is past, or it expects runs, none is scheduled and nothing says when it was\n"
         "            # added), else \"Not run yet\".\n")
    _sub(root, "dashboard/build.py",
         "(r.get(\"expect_every_hours\") and not next_run)\n",
         "(r.get(\"expect_every_hours\") and not next_run and not added)\n")
