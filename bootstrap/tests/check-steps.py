#!/usr/bin/env python3
"""check-steps.py: bootstrap/steps.json is a well-formed list of the quick start's steps.

    check-steps.py <kit root>

1. Every step has the required fields with the right types: a unique id, a
   title, run text, a kind (script, browser, machine or manual), a part, a
   link, a check and minutes > 0; `optional`, when present, is a boolean.
2. Every check is config, verify (with groups verify.sh knows), files (with
   a fleet repo and a path) or ask; step 0 is the config check; a script
   step is never an ask. Exactly one ask check carries "record": "content"
   (status.sh also reads add-content.sh's record for it).
3. Every script a step runs (the first word of a `code` span, or the one
   after `bash`) exists in the kit, and every starter/<folder> it names is a
   folder there. Every file a files check names exists in that repo's
   starter tree (lib/common.sh's kit_tree), so a merged starter pull request
   is what puts it there.
4. Every link is docs/<page>.md#<anchor> for a real heading of that page
   (GitHub's anchor rules, duplicates numbered), or an https URL.
5. Every step has exactly one track, base or evals, and the base steps run
   on their own. A verify check runs with its step's track (verify.sh
   --track), so a check is a (track, group) pair: step 0 and the content
   step are base; every group a step checks has something on that step's
   track (lib/common.sh's group_tracks: a base step never checks what lives
   only in skills-evals or serves only it, and an evals step never checks a
   base-only group); no files entry is checked by both tracks; and every
   prerequisite of a check (installs:<app> needs apps:<app> on the App's
   own track; a repository variable group needs the Apps whose ids it holds
   on that track; a values group kept in an environment needs environments;
   settings needs variables) is checked by the same step (one command,
   add-evals.sh, sets up both) or an earlier step of the same
   track, or, for an evals step's need on the base track, by any base step
   (/adopt-evals runs every base step first).
6. The step that sets the Loop worker's fire URL and bearer comes before the
   first evals step that runs create-environments.sh, which flips EVALS_REPO
   to skills-evals (after which a scheduled Loop worker fire needs both).

Prints "N assertions passed" and exits 1 on any failure. Standard library only.
"""
import json
import pathlib
import re
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import mdlinks  # noqa: E402

ROOT = pathlib.Path(sys.argv[1]).resolve()
B = ROOT / "bootstrap"
STEPS = json.loads((B / "steps.json").read_text(encoding="utf-8"))["steps"]
KINDS = {"script", "browser", "machine", "manual"}
TRACKS = {"base", "evals"}
passed = failed = 0


def check(desc, cond):
    global passed, failed
    if cond:
        passed += 1
    else:
        failed += 1
        print("FAIL:", desc)


def bash(expr):
    return subprocess.run(["bash", "-c", f'. "$1/lib/common.sh"; {expr}', "_", str(B)],
                          capture_output=True, text=True, check=True).stdout


FLEET = bash('printf "%s\\n" "${FLEET_REPOS[@]}"').split()
TREE = {r: bash(f"kit_tree {r}").strip() for r in FLEET}
APPS = bash('for e in "${APPS[@]}"; do printf "%s\\n" "${e%%|*}"; done').split()
VALUE_GROUPS = set(bash('for e in "${OTHER_VALUES[@]}"; do IFS="|" read -r _ _ _ n _ <<<"$e"; value_group "$n"; done').split())
TASKS = bash('printf "%s\\n" "${REGEN_TASKS[@]}"').split()
APP_KEYS = dict(l.split("|") for l in bash('for e in "${APPS[@]}"; do IFS="|" read -r a _ _ _ _ _ _ k _ <<<"$e"; for x in $k; do printf "%s|%s\\n" "$x" "$a"; done; done').split())
VAR_GROUPS = [l.split("|") for l in bash('for e in "${REPO_VARIABLES[@]}"; do IFS="|" read -r r _ s g <<<"$e"; printf "%s|%s|%s\\n" "$g" "${s#cfg:}" "$(variable_track "$r" "$s")"; done').split()]
ENV_VALUE_GROUPS = set(bash('for e in "${OTHER_VALUES[@]}"; do IFS="|" read -r _ env _ n _ <<<"$e"; [ "$env" = - ] || value_group "$n"; done').split())
APP_TRACK = dict(l.split("|") for l in bash('for e in "${APPS[@]}"; do printf "%s|%s\\n" "${e%%|*}" "$(app_track "${e%%|*}")"; done').split())


def group_tracks(g):
    return set(bash(f"group_tracks {g}").split())
check(f"the registries were read: {FLEET}", len(FLEET) == 6 and all(TREE.values()) and APPS and VALUE_GROUPS and TASKS)


def group_known(g):
    kind, _, arg = g.partition(":")
    if not arg:
        return g in {"repos", "labels", "branches", "environments", "variables", "federation", "settings", "fleet-worker", "prompt-audit", "repos-yml"}
    return {"apps": arg in APPS, "installs": arg in APPS, "values": arg in VALUE_GROUPS,
            "regen": arg in TASKS}.get(kind, False)


check("steps.json lists steps", len(STEPS) > 0)
ids = [s.get("id") for s in STEPS]
check(f"step ids are unique: {ids}", len(ids) == len(set(ids)))
check("the first step is 0", ids[:1] == ["0"])
check("one step is closed by add-content.sh's record",
      sum((s.get("check") or {}).get("record") == "content" for s in STEPS) == 1)
for s in STEPS:
    sid = s.get("id")
    for field, kind in (("id", str), ("title", str), ("run", str), ("kind", str), ("part", str),
                        ("link", str), ("check", dict), ("minutes", int)):
        check(f"step {sid}: {field} is a {kind.__name__}", isinstance(s.get(field), kind) and s.get(field) != "")
    check(f"step {sid}: id is a number", re.fullmatch(r"\d+", str(sid)) is not None)
    check(f"step {sid}: kind is one of {sorted(KINDS)}", s.get("kind") in KINDS)
    check(f"step {sid}: minutes > 0", isinstance(s.get("minutes"), int) and s["minutes"] > 0)
    check(f"step {sid}: optional, if present, is a boolean", isinstance(s.get("optional", False), bool))
    check(f"step {sid}: no fields from the old guide", "phase" not in s and "section" not in s)
    check(f"step {sid}: track is one of {sorted(TRACKS)}: {s.get('track')!r}", s.get("track") in TRACKS)

    c = s.get("check") or {}
    t = c.get("type")
    check(f"step {sid}: check type is config, verify, files or ask", t in ("config", "verify", "files", "ask"))
    check(f"step {sid}: only step 0 is the config check", (t == "config") == (sid == "0"))
    if t == "verify":
        groups = c.get("groups")
        check(f"step {sid}: verify names groups", isinstance(groups, list) and len(groups) > 0)
        for g in groups if isinstance(groups, list) else []:
            check(f"step {sid}: verify group {g!r} is one verify.sh knows", isinstance(g, str) and group_known(g))
    if t == "files":
        files = c.get("files") if isinstance(c.get("files"), list) else []
        check(f"step {sid}: files names at least one file", len(files) > 0)
        for f in files:
            repo, path = f.get("repo"), f.get("path", "")
            check(f"step {sid}: {repo} is a fleet repo", repo in TREE)
            if repo in TREE:
                check(f"step {sid}: starter/{TREE[repo]}/{path} exists",
                      bool(path) and (ROOT / "starter" / TREE[repo] / path).is_file())
    if s.get("kind") == "script":
        check(f"step {sid}: a script step is checked against the real state, not asked", t in ("verify", "files"))
    if "record" in c:
        check(f"step {sid}: record is \"content\", on an ask check", c.get("record") == "content" and t == "ask")

    # 3. what it runs exists
    for span in re.findall(r"`([^`]+)`", s.get("run", "")):
        words = span.split()
        cmd = words[1] if words[0] == "bash" and len(words) > 1 else words[0]
        if re.fullmatch(r"(bootstrap|starter)/\S+\.(sh|py)", cmd):
            check(f"step {sid}: {cmd} exists", (ROOT / cmd).is_file())
        for w in words:
            if re.fullmatch(r"starter/[\w-]+", w):
                check(f"step {sid}: {w}/ is a starter folder", (ROOT / w).is_dir())

    # 4. the link resolves
    link = s.get("link", "")
    if link.startswith("https://"):
        check(f"step {sid}: {link} is an https URL with a host", re.fullmatch(r"https://[\w.-]+(/\S*)?", link) is not None)
    else:
        m = re.fullmatch(r"docs/[\w-]+\.md#[\w-]+", link)
        why = mdlinks.resolve(ROOT / "README.md", link) if m else "not docs/<page>.md#<anchor>"
        check(f"step {sid}: {link}: {why}", why is None)

# 5. tracks: the base steps form a setup of their own
def targets(s):
    """The step's checks, as (track, check) pairs."""
    c = s.get("check") or {}
    tr = s.get("track")
    if c.get("type") == "verify":
        return {(tr, g) for g in c.get("groups") or [] if isinstance(g, str)}
    if c.get("type") == "files":
        return {(tr, f"files:{f.get('repo')}:{f.get('path')}") for f in c.get("files") or [] if isinstance(f, dict)}
    return set()


def needs(tr, g):
    kind, _, arg = g.partition(":")
    if kind == "installs":
        return {(APP_TRACK.get(arg), f"apps:{arg}")}
    if g in {grp for grp, _, _ in VAR_GROUPS}:
        return {(tr, f"apps:{APP_KEYS[k]}") for grp, k, vt in VAR_GROUPS if grp == g and vt == tr and k in APP_KEYS}
    if kind == "values" and arg in ENV_VALUE_GROUPS:
        return {(tr, "environments")}
    if g == "settings":   # the engine refuses to plan while a bypass App id is unset
        return {(tr, "variables")}
    return set()


check(f"the prerequisite registries were read: {sorted(APP_KEYS.values())}, {VAR_GROUPS}",
      set(APP_KEYS.values()) == set(APPS) and VAR_GROUPS and ENV_VALUE_GROUPS and set(APP_TRACK.values()) == TRACKS)
check("step 0 is a base step", any(s.get("id") == "0" and s.get("track") == "base" for s in STEPS))
check("the content step is a base step",
      all(s.get("track") == "base" for s in STEPS if (s.get("check") or {}).get("record") == "content"))
for s in STEPS:
    tr = s.get("track")
    for _, g in sorted(targets(s)):
        if not g.startswith("files:") and group_known(g):
            check(f"step {s.get('id')} ({tr}): {g} checks something on the {tr} track", tr in group_tracks(g))
files_by_track = {tr: {g for s in STEPS if s.get("track") == tr for t, g in targets(s) if g.startswith("files:")} for tr in TRACKS}
check(f"no files entry is checked by a base and an evals step: {sorted(files_by_track['base'] & files_by_track['evals'])}",
      not files_by_track["base"] & files_by_track["evals"])
all_base = set().union(*[targets(s) for s in STEPS if s.get("track") == "base"])
seen = set()
for s in STEPS:
    tr = s.get("track")
    if tr not in TRACKS:
        continue
    for _, g in sorted(targets(s)):
        missing = sorted(f"{t}:{n}" for t, n in needs(tr, g) - seen - targets(s) - (all_base if tr == "evals" else set()))
        check(f"step {s.get('id')} ({tr}): {g} needs {missing}, which neither it nor an earlier step of that track checks",
              not missing)
    seen |= targets(s)

# fleet-worker-fire.yml fires the Loop worker on schedule once EVALS_REPO names
# a repo, and fails while its fire URL or bearer is unset. The evals track's
# first create-environments.sh run flips EVALS_REPO (lib/common.sh, evals:state), so
# the step that sets the Loop worker's URL and bearer must come first, or a
# scheduled fire between the two steps is red.
pos = {s.get("id"): i for i, s in enumerate(STEPS)}
loop_steps = [s["id"] for s in STEPS
              if "LOOP_WORKER_FIRE_URL" in s.get("run", "") and "LOOP_WORKER_FIRE_BEARER" in s.get("run", "")]
flip_steps = [s["id"] for s in STEPS
              if s.get("track") == "evals" and "bootstrap/create-environments.sh" in s.get("run", "")]
check(f"one step sets the Loop worker's fire URL and bearer: {loop_steps}", len(loop_steps) == 1)
check("an evals step runs create-environments.sh, whose first run there sets EVALS_REPO to the repo",
      len(flip_steps) > 0)
if len(loop_steps) == 1 and flip_steps:
    check(f"step {loop_steps[0]} (Loop worker fire URL and bearer) comes before step {flip_steps[0]} "
          "(EVALS_REPO flips to skills-evals)", pos[loop_steps[0]] < pos[flip_steps[0]])

# Two texts tell the adopter to run create-environments.sh outside steps.json:
# create-apps.sh's closing hint (step 6 on the base, 33 on the evals track)
# and the /adopt-evals skill's catch for the first evals steps. Neither may
# send them to it on the evals track before the Loop worker step, or
# EVALS_REPO flips first (targeted: these are prose, not a schema).
if len(loop_steps) == 1 and flip_steps:
    lw, fl = loop_steps[0], flip_steps[0]
    hint = [l for l in (B / "create-apps.sh").read_text(encoding="utf-8").splitlines()
            if l.startswith("log ") and "create-environments.sh again" in l]
    check(f"create-apps.sh's closing hint names step {fl} after step {lw}: {hint}",
          len(hint) == 1 and f"step {fl}, after step {lw}" in hint[0])
    skill = (ROOT / ".claude" / "skills" / "adopt-evals" / "SKILL.md").read_text(encoding="utf-8")
    # The passages about what happens up to the flip: they name
    # create-environments.sh and a step that comes no later than it.
    paras = [p for p in re.split(r"\n\s*\n|\n- ", skill) if "create-environments.sh" in p
             and any(pos.get(n, len(STEPS)) <= pos[fl] for n in re.findall(r"[Ss]teps? (\d+)", p))]
    check("the /adopt-evals skill names create-environments.sh before the flip", bool(paras))
    for p in paras:
        check(f"/adopt-evals: a passage naming create-environments.sh puts step {lw} before step {fl}: {p[:80]!r}",
              f"step {lw}" in p and (f"step {fl}" not in p or p.index(f"step {lw}") < p.index(f"step {fl}")
                                     or f"before step {fl}" in p))

# The cost sentence in docs/before-you-start.md quotes the step counts.
EXPECTED_COUNTS = tuple(str(n) for n in (len(STEPS), sum(s.get("track") == "base" for s in STEPS),
                                         sum(s.get("track") == "evals" for s in STEPS)))
COUNT_RE = re.compile(r"(\d+) steps \((\d+) base,\s+(\d+) evals\)")
m = COUNT_RE.search((ROOT / "docs" / "before-you-start.md").read_text(encoding="utf-8"))
check("docs/before-you-start.md says '<N> steps (<B> base, <E> evals)' with steps.json's counts "
      f"{EXPECTED_COUNTS[0]} steps ({EXPECTED_COUNTS[1]} base, {EXPECTED_COUNTS[2]} evals); found "
      f"{m.groups() if m else 'no such sentence'}", bool(m) and m.groups() == EXPECTED_COUNTS)

print(f"{passed} assertions passed, {failed} failed")
sys.exit(1 if failed else 0)
