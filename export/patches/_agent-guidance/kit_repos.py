"""DECISIONS C11: repos.yml (and the dated-phrasing allowlist) name only the kit's repos.

repos.yml is live config: sync.sh delivers to `skills_bootstrap.repos`,
check-registry.js holds `repos` and `out_of_scope` to a partition, and
check-cron-coverage.js expects every `cron_coverage.fleet` name checked out.
The source names the owner's other repos (personal tools, scratch repos,
forks); an adopter has none of them. Each block below is cut whole, with the
comment that explains that entry. The comments about the lists as a whole
stay, as history.

Runs on the substituted tree. After the cuts it checks that every repo the
file names is in `kit_repos` (manifests/_common.yml).
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

# The invented owners the substituted tree is written for (manifests/_common.yml, C2).
OWNERS = ("example-adopter-two", "example-adopter")
# The invented name of the retired registry (C1), which the comments keep as history.
HISTORY = {"retired-agentskills"}


def names_outside_kit(text: str, kit: set) -> list:
    """Every `<owner>/<repo>` in the text, comments included, whose repo is
    neither a kit repo nor the retired registry's invented name."""
    owners = "|".join(re.escape(o) for o in OWNERS)
    return sorted({m.group(1) for m in re.finditer(rf"\b(?:{owners})/([A-Za-z0-9._-]+)", text)} - kit - HISTORY)


def _cut(text: str, start: str, end: str | None, where: str) -> str:
    """Remove from `start` (inclusive) to `end` (exclusive); each once."""
    if text.count(start) != 1:
        raise SystemExit(f"kit_repos: {where}: expected 1 of {start[:60]!r}, found {text.count(start)}")
    i = text.index(start)
    if end is None:
        return text[:i]
    j = text.find(end, i + len(start))
    if j < 0 or text.count(end) != 1:
        raise SystemExit(f"kit_repos: {where}: expected 1 of {end[:60]!r} after the start")
    return text[:i] + text[j:]


def _first_present(text: str, starts: tuple) -> str:
    """The first of `starts` the text has; else the first, so `_cut` names it."""
    return next((s for s in starts if s in text), starts[0])


def _replace(text: str, old: str, new: str, where: str) -> str:
    if text.count(old) != 1:
        raise SystemExit(f"kit_repos: {where}: expected 1 of {old[:60]!r}, found {text.count(old)}")
    return text.replace(old, new)


# (start, end): each removes one or more entries with their comments. A tuple
# start is alternatives: the cut starts at the first one the text has.
REPOS_YML_CUTS = [
    # skills_bootstrap.repos
    ("    # lock: committed — Adam-S-Daniel/ai-usage-dashboard#7",
     "    # example-site-platform gitignores"),
    ("    # lock: committed — PR #8 merged 2026-08-19.\n    - fastmail-actions\n",
     "    # lock: committed — PR #134 merged 2026-08-16"),
    ("    # The `scratch-` prefix is a misnomer",
     "    # lock: committed — PR #9 merged 2026-08-19.\n    - wsl-automation\n"),
    # skills_bootstrap.out_of_scope: the scratch, dormant and feed repos. The
    # source's first entry here was scratch-claude-001 until the owner retired
    # that repo in December 2026; with the entry gone, the dormant block's
    # comment comes first. Either start cuts the same lines, so a pin on
    # either side of that change exports the same file.
    (("    - repo: scratch-claude-001\n",
      "    # Dormant: no human commit since 2026-03"),
     "  # Forks and archived repos are NOT listed above"),
]

REPOS_YML_LINES = [
    # The header's note on forks named two of the source owner's forks as
    # "the current forks". An adopter has other forks or none: the rule stays,
    # the names go.
    ("#     it. example-adopter/OctopusDeploy-Api and example-adopter/SonosAmpJuicePi are\n"
     "#     the current forks. To sync one, it would have to stop being a fork; there\n"
     "#     is no entry here that could include it.\n",
     "#     it. To sync a fork, it would have to stop being a fork; there is no\n"
     "#     entry here that could include it.\n"),
    # cron_coverage.fleet
    ("    - ai-usage-dashboard\n", ""),
    # The source owner's AWS cost-alert repo and Claude Platform Terraform repo
    # (re-pin 2026-12-10 and 2026-12-11): an adopter has no copy of either.
    ("    # Cost alerts and the workflow scheduler for the AWS account behind\n"
     "    # example-site-a and example-site-b. The sync's dependabot-auto-merge.yml\n"
     "    # runs weekly (cron), its planned hourly collector is a cron someone will\n"
     "    # depend on, and it carries its own scheduled-run-health.yml caller\n"
     "    # (private-infra-repo#3). Added 2026-12-11 (_agent-guidance#725).\n"
     "    - private-infra-repo\n", ""),
    ("    - claude-memory-map\n", ""),
    ("    # Terraform for the Claude Platform organization. The sync's\n"
     "    # dependabot-auto-merge.yml runs weekly (cron), and the repo carries its\n"
     "    # own scheduled-run-health.yml caller. Added 2026-12-10.\n"
     "    - private-platform-repo\n", ""),
    # The base track has no skills-evals, and a name neither owner has fails
    # dependabot-config-health.yml every day. The evals track adds it
    # (bootstrap/regenerate.sh evals-fleet), in place of this comment: its
    # first words are bootstrap/lib/coverage_fleet.py's MARKER.
    ("    - skills-evals\n",
     "    # skills-evals is not listed while you have no such repo: a name neither\n"
     "    # owner has fails dependabot-config-health.yml every day. The adoption\n"
     "    # kit's bootstrap/regenerate.sh evals-fleet puts it here, in place of\n"
     "    # this comment, with the evals track.\n"),
    ("    - fastmail-actions\n", ""),
    ("    - rss-inator\n", ""),
    # The source owner's small public library (re-pin 2026-11-23), added to
    # cron_coverage.fleet; an adopter has no copy of it.
    ("    - claude-plan-usage-estimator\n", ""),
    # The source owner's security-alerts snapshot repo (re-pin 2026-11-03).
    ("    # collect.yml snapshots the fleet's security alerts daily (cron), and the\n"
     "    # daily triage routine reads that snapshot, so a silent cron failure there\n"
     "    # starves the routine. Added 2026-11-03 (_agent-guidance#423).\n"
     "    - security-alerts\n", ""),
    # The sync's exclusion of the kit's own repo (re-pin 2026-11-03). The kit
    # is the adopter's setup tool, not a repo of the adopter's fleet.
    ("#\n"
     "#   \u2022 acsi-kit, the public adoption kit. Adopters clone it and run Claude\n"
     "#     Code in the clone, so a managed AGENTS.md there (and the hooks the sync\n"
     "#     delivers with it) would load this fleet's rules into their setup\n"
     "#     session. Its agent-checks workflow and .githooks/ are copied by hand\n"
     "#     instead. Being off this list does NOT keep fleet-wide passes away: run\n"
     "#     by hand, they reach it anyway. acsi-kit#201 moved its crons onto the\n"
     "#     AWS workflow scheduler (private-infra-repo) with a hand copy of this sync's\n"
     "#     scheduler.d/dependabot-auto-merge.yml, and acsi-kit#206 reverted it.\n"
     "#     Its crons stay in each workflow's `on: schedule`, because a clone has\n"
     "#     no scheduler to dispatch them. Leave it out of any scheduler migration;\n"
     "#     private-infra-repo's EXCLUDED_REPOS and a test in acsi-kit refuse one.\n"
     "#   \u2022 verify-actions-lock is NOT excluded, although it is a published Action:\n"
     "#     the sync reaches it like any fleet repo, with the stub AGENTS.md, the\n"
     "#     agent-checks runner, CI check and guard, and skills-bootstrap per its\n"
     "#     skills.lock. Until ADR 0043 step 5 it also gets the owner payload and\n"
     "#     its hooks; after it, the contributor file in their place. Whether to\n"
     "#     exclude it is a separate question.\n"
     "exclude:\n  - acsi-kit\n", "exclude: []\n"),
    # cron_coverage.fleet audits the kit's own daily re-sync in the source
    # fleet (re-pin 2026-11-09). An adopter's fleet has no copy of the kit.
    ("    # The public adoption kit. It is excluded from the AGENTS.md sync above,\n"
     "    # but its resync.yml runs daily, and it failed every day from 2026-11-04\n"
     "    # to 2026-11-09 with no fleet watcher seeing it. It carries its own\n"
     "    # scheduled-run-health.yml caller (acsi-kit#31), so it is audited like\n"
     "    # any other repo here (_agent-guidance#492). Its crons stay with GitHub,\n"
     "    # never the workflow scheduler: see `exclude:` above.\n"
     "    - acsi-kit\n", ""),
    # cron_coverage.fleet audits the shared lockfile-check action's weekly
    # release watch (re-pin 2026-11-12). The kit's workflows use the public
    # action; an adopter's fleet has no copy of its repo.
    ("    # The shared `uses:` action behind the lockfile check (ADR 0024). Its\n"
     "    # upstream-release-watch.yml runs weekly (cron) and opens an issue when a\n"
     "    # gh-actions-lock release is past the 7-day wait, and it carries its own\n"
     "    # scheduled-run-health.yml caller. Moved from `out_of_scope:` on\n"
     "    # 2026-11-10, once it had a cron (verify-actions-lock#23).\n"
     "    - verify-actions-lock\n", ""),
]


# The dated-phrasing allowlist (agent-checks' warning pass) matches entries by
# repo, so an entry for a repo outside the kit is dead config naming the
# source owner's personal tool repo. The template and this repo's own
# delivered copy; the other repos copy the template (their manifests'
# copy_from_kit), as the sync delivers it.
ALLOWLIST_FILES = ["templates/agent-checks/dated-phrasing-allowlist.txt",
                   ".githooks/dated-phrasing-allowlist.txt"]
ALLOWLIST_LINES = [
    ("example-adopter/ai-usage-dashboard AGENTS.md :: tested 2026-10-20\n", ""),
]

# A test that pinned the list's size to the source fleet's. Five is the base
# track's fleet: the starter's list leaves `skills-evals` out (above) and step
# 11 drops the three example repos.
TEST_EDITS = [
    ("test/test-prompt-audit-sweep.js",
     "fleet.includes('_agent-guidance') && fleet.length >= 10);",
     "fleet.includes('_agent-guidance') && fleet.length >= 5);  // the kit's base repos (DECISIONS C11)"),
]


def apply(root: Path, ctx) -> None:
    kit = set(ctx["common"]["kit_repos"])
    path = root / "repos.yml"
    text = path.read_text(encoding="utf-8")
    for start, end in REPOS_YML_CUTS:
        if isinstance(start, tuple):
            start = _first_present(text, start)
        text = _cut(text, start, end, "repos.yml")
    for old, new in REPOS_YML_LINES:
        text = _replace(text, old, new, "repos.yml")
    # cron_coverage.out_of_scope: every entry is a repo outside the kit.
    head, sep, tail = text.partition("  out_of_scope:\n    # Scratch and unexamined.")
    if not sep:
        raise SystemExit("kit_repos: repos.yml: cron_coverage.out_of_scope not found")
    text = head + ("  # The kit's repos are all audited, so nothing is out of scope yet (DECISIONS\n"
                   "  # C11 dropped the source's scratch repos and forks). Add a repo here, with\n"
                   "  # a comment saying why, when it should not be audited.\n"
                   "  out_of_scope: []\n")
    path.write_text(text, encoding="utf-8")

    for rel in ALLOWLIST_FILES:
        p = root / rel
        a = p.read_text(encoding="utf-8")
        for old, new in ALLOWLIST_LINES:
            a = _replace(a, old, new, rel)
        stray = sorted({ln.split()[0].split("/", 1)[-1] for ln in a.splitlines()
                        if ln.strip() and not ln.startswith("#") and ln.split()[0] != "*"} - kit)
        if stray:
            raise SystemExit(f"kit_repos: {rel} still names repos outside the kit: {stray}")
        p.write_text(a, encoding="utf-8")

    for rel, old, new in TEST_EDITS:
        p = root / rel
        p.write_text(_replace(p.read_text(encoding="utf-8"), old, new, rel), encoding="utf-8")

    doc = yaml.safe_load(text)
    sb = doc["skills_bootstrap"]
    named = list(sb["repos"]) + [e["repo"] for e in sb["out_of_scope"]]
    named += list(doc["cron_coverage"]["fleet"]) + list(doc["cron_coverage"]["out_of_scope"])
    stray = sorted(set(named) - kit)
    if stray:
        raise SystemExit(f"kit_repos: repos.yml still names repos outside the kit: {stray}")
    # The comments too: an owner-qualified name there (`<owner>/<repo>`, a
    # lexical token) must be a kit repo, so a note about the source owner's
    # other repos cannot ride along.
    stray = names_outside_kit(text, kit)
    if stray:
        raise SystemExit(f"kit_repos: repos.yml's text still names repos outside the kit: {stray}")
