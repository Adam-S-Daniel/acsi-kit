"""owner_forms.py: stage a starter tree the way copy-starter.sh does, for run_suites.py.

An adopter's tree has their owner names, not the export's invented ones, and
a one-owner adopter's two owners are one. The kit's CI ran each suite only in
the invented form, so a test that holds for `example-adopter` and
`example-adopter-two` and for nothing else shipped green (DECISIONS,
One-owner fleets). `stage()` gives a copied tree one of three forms:

  invented  the tree as exported (no change);
  one       --owner acme-solo --owner-two ACME-Solo: one account. The case
            difference is deliberate: logins compare case-insensitively, and
            substitute.py's collapse has to see through it. This form also has
            the recommended content, as `add-content.sh --items recommended`
            installs it (CONTENT, starter_with_content);
  two       --owner zeta-user --owner-two Alpha-Org: two accounts whose names
            sort the other way round from the invented ones, and the
            documented "drop the example repos" step done (below).

For `one` and `two` it runs bootstrap/lib/substitute.py, plan_sizing.py
(`--plan max5x`), time_zone.py (a zone that is not the export's UTC, ZONES),
the explorer page rebuild for a tree with explorer/display.json (npm ci and
node build.js, then build.js --check, as copy-starter.sh step 2c does: the
pages embed the zone), staged_generated.py and repin.py in that order, as
copy-starter.sh does;
repin.py is last, because a pin is the digest of a file as the steps before it
left it. Form `two` then
removes the example repos' rows with bootstrap/lib/example_repos.py. Fewer
rows than expected is an error: a tree that no longer has them needs that
module's table changed.

An adopter's skills-evals CI checks out their _agent-guidance and registry
beside it, and some of its tests compare the trees only then. So an adopter
form of a tree in SIBLINGS gets those trees beside it, staged the same way.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
BOOTSTRAP_LIB = KIT / "bootstrap" / "lib"
# starter folder -> the repo it becomes (bootstrap/lib/common.sh's kit_tree,
# the other way round); staged_generated.py matches waivers by repo name.
REPO_NAMES = {"agent-guidance": "_agent-guidance", "agent-skills": "acsi-agentskills",
              "agent-skills-private": "acsi-agentskills-private"}

# form -> (owner, owner-two, name, noreply). `invented` is not staged.
FORMS = {
    "one": ("acme-solo", "ACME-Solo", "Acme Solo", "0+acme-solo@users.noreply.github.com"),
    "two": ("zeta-user", "Alpha-Org", "Zeta User", "0+zeta-user@users.noreply.github.com"),
}
CHOICES = ("invented", "one", "two")
# form -> the TIME_ZONE the copy is given: neither is the export's UTC, and one
# is not a whole number of hours from it. Asia/Kolkata is also a name Node's
# Intl renames (to Asia/Calcutta): _agent-guidance's
# scripts/base-md-merge-window.js accepts it since the source's c8cdbd4, which
# the kit's pin includes, so a staged copy proves that fix holds.
ZONES = {"one": "America/Chicago", "two": "Asia/Kolkata"}


# form -> the optional content (add-content.sh's --items) its trees are given.
CONTENT = {"one": "recommended"}
# starter folder -> the starter folders its CI checks out beside it.
SIBLINGS = {"skills-evals": ("agent-guidance", "agent-skills")}


class FormError(Exception):
    pass


def drop_example_repos(tree: Path, kit_name: str) -> list:
    """Remove the example repos' rows, as regenerate.sh's example-repos task
    does. Imported here, not above: a copy of export/ alone still loads."""
    sys.path.insert(0, str(BOOTSTRAP_LIB))
    import example_repos
    try:
        return example_repos.drop_example_repos(tree, kit_name)
    except example_repos.FormError as e:
        raise FormError(str(e)) from None


def _run(argv, env=None):
    p = subprocess.run([sys.executable, "-I", *argv], capture_output=True, text=True, env=env)
    if p.returncode != 0:
        raise FormError(f"{next(Path(a).name for a in argv if not a.startswith('-'))} exited {p.returncode}: {(p.stderr or p.stdout).strip()[-1500:]}")


def starter_with_content(form: str, tmp: Path, env=None) -> Path:
    """The starter/ the form's trees are copied from: the kit's own, or a copy
    under `tmp` with the form's optional content installed by content.py."""
    spec = CONTENT.get(form)
    if spec is None:
        return KIT / "starter"
    kit = tmp / "kit-with-content"
    skip = shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache", "node_modules")
    for name in ("starter", "library"):
        shutil.copytree(KIT / name, kit / name, symlinks=True, ignore=skip)
    (kit / "bootstrap").mkdir()
    shutil.copy2(KIT / "bootstrap" / "content-catalog.json", kit / "bootstrap")
    _run(["-B", str(BOOTSTRAP_LIB / "content.py"), "install", "--kit", str(kit), "--items", spec,
          "--record", str(kit / "content-choices.json")], env)
    return kit / "starter"


def rebuild_explorer(tree: Path, env=None) -> None:
    """Rebuild skills-evals' explorer pages from explorer/display.json, as
    copy-starter.sh does after it writes the zone; a tree without it is left alone."""
    explorer = tree / "explorer"
    if not (explorer / "display.json").is_file():
        return
    for argv in (["npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund", "--silent"],
                 ["node", "build.js"], ["node", "build.js", "--check"]):
        p = subprocess.run(argv, cwd=explorer, capture_output=True, text=True, env=env)
        if p.returncode != 0:
            raise FormError(f"explorer/: {' '.join(argv)} exited {p.returncode}: {(p.stderr or p.stdout).strip()[-1500:]}")
    shutil.rmtree(explorer / "node_modules", ignore_errors=True)


def stage(tree: Path, kit_name: str, form: str, env=None) -> None:
    """Give the copied tree at `tree` the names and edits of `form`."""
    if form not in CHOICES:
        raise FormError(f"unknown owner form {form!r}; want one of {', '.join(CHOICES)}")
    if form == "invented":
        return
    owner, owner_two, name, noreply = FORMS[form]
    _run([str(BOOTSTRAP_LIB / "substitute.py"), str(tree), "--owner", owner, "--owner-two", owner_two,
          "--name", name, "--noreply", noreply, "--loop-bot", f"{owner.lower()}-eval-improve[bot]"], env)
    _run([str(BOOTSTRAP_LIB / "plan_sizing.py"), str(tree), "--plan", "max5x"], env)
    _run([str(BOOTSTRAP_LIB / "time_zone.py"), str(tree), "--zone", ZONES[form]], env)
    rebuild_explorer(tree, env)
    _run([str(BOOTSTRAP_LIB / "staged_generated.py"), str(tree), "--repo-name", REPO_NAMES.get(kit_name, kit_name)], env)
    _run([str(BOOTSTRAP_LIB / "repin.py"), str(tree)], env)
    if form == "two":
        drop_example_repos(tree, kit_name)
