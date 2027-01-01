"""The dashboard's Setup tab (starter/skills-evals/dashboard/setup.yml) against the kit it describes.

The list is written in skills-evals, where the page is built. Everything it names must
exist in the trees an adopter gets, or the page would call a complete setup incomplete.
"""
from __future__ import annotations

import re
from pathlib import Path

import yaml

KIT = Path(__file__).resolve().parents[2]
STARTER = KIT / "starter"
DOC = yaml.safe_load((STARTER / "skills-evals" / "dashboard" / "setup.yml").read_text(encoding="utf-8"))
COMPONENTS = [c for g in DOC["groups"] for c in g["components"]]
PIECES = [(c["id"], p) for c in COMPONENTS for p in c["pieces"]]
TAUGHT = "\n".join(p.read_text(encoding="utf-8") for p in
                   [KIT / "bootstrap" / "lib" / "common.sh", *sorted((KIT / "docs").glob("*.md"))])
TREES = {"_agent-guidance": "agent-guidance", "acsi-agentskills": "agent-skills",
         "acsi-agentskills-private": "agent-skills-private"}


def tree(repo: str) -> Path:
    return STARTER / TREES.get(repo, repo)


def slug(heading: str) -> str:
    return re.sub(r"[^a-z0-9 _-]", "", heading.lstrip("#").strip().lower()).replace(" ", "-")


def test_every_guide_link_opens_a_heading() -> None:
    for c in COMPONENTS:
        page, _, anchor = c["guide"].partition("#")
        heads = [slug(x) for x in (KIT / "docs" / page).read_text(encoding="utf-8").splitlines() if x.startswith("#")]
        assert anchor in heads, f"{c['id']}: docs/{c['guide']}"


def test_every_file_workflow_and_step_exists() -> None:
    for cid, p in PIECES:
        if "file" in p:
            assert (tree(p["file"]["repo"]) / p["file"]["path"]).is_file(), f"{cid}: {p['file']}"
        spec = p.get("values") or p.get("app") or p.get("environment") or p.get("workflow")
        if not spec:
            continue
        flows = tree(spec["repo"]) / ".github" / "workflows"
        for name in filter(None, [spec["name"] if "workflow" in p else None, spec.get("used_in")]):
            assert (flows / name).is_file(), f"{cid}: {name}"
        if p.get("proof"):
            jobs = yaml.safe_load((flows / p["proof"]["workflow"]).read_text(encoding="utf-8"))["jobs"].values()
            steps = [s.get("name", "") for j in jobs for s in j.get("steps", [])]
            assert any(s.startswith(p["proof"]["step"]) for s in steps), f"{cid}: {p['proof']}"


def test_every_secret_variable_and_environment_is_one_the_kit_sets_up() -> None:
    for cid, p in PIECES:
        spec = p.get("values") or p.get("app") or {}
        names = [n.partition(":")[2] for n in spec.get("names", [])]
        names += [p["environment"]["name"]] if "environment" in p else []
        names += [spec["environment"]] if spec.get("environment") else []
        for name in names:
            assert name in TAUGHT, f"{cid}: neither bootstrap/lib/common.sh nor docs/ names {name}"
