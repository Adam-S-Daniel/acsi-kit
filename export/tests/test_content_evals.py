"""What an optional item's fixtures and guidance sections need in skills-evals.

A new skills-evals repo's required check wants every fixture on a list
(evals/scheduled.yml, unscheduled.yml or scope-auto.yml) and the section list
equal to _agent-guidance's manifest. Both failed for an adopter who chose
optional content, on their first evals pull request.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

KIT = Path(__file__).resolve().parents[2]
EVALS = KIT / "starter" / "skills-evals"
MANIFEST = KIT / "starter" / "agent-guidance" / "agents-md" / "eval-coverage.yml"
TOOL = KIT / "bootstrap" / "lib" / "guidance_ids.py"


def _rows(text: str) -> set:
    return {line.split("- path: ", 1)[1].strip() for line in text.splitlines() if line.startswith("  - path: ")}


def test_every_library_fixture_brings_its_row():
    import yaml
    checked, missing = 0, []
    for tree in sorted((KIT / "library").glob("*/*/skills-evals")):
        rows = set()
        for name in ("scheduled-rows.yml", "unscheduled-rows.yml", "paused-rows.yml"):
            frag = tree / "fragments" / name
            if frag.is_file():
                rows |= _rows(frag.read_text(encoding="utf-8"))
        for fixture in sorted((tree / "files").glob("evals/**/fixture.yaml")):
            if yaml.safe_load(fixture.read_text(encoding="utf-8")).get("draft"):
                continue
            checked += 1
            path = str(fixture.parent.relative_to(tree / "files"))
            if path not in rows:
                missing.append(path)
    assert checked and missing == []


def _tree(tmp_path) -> Path:
    for rel in ("tool/test/guidance-ids.json", "explorer/glosses.yml"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_bytes((EVALS / rel).read_bytes())
    return tmp_path


def _run(tree: Path, manifest: Path):
    return subprocess.run([sys.executable, "-I", "-B", str(TOOL), str(tree), str(manifest)],
                          capture_output=True, text=True)


def test_the_shipped_section_list_is_the_kits_own_manifest(tmp_path):
    tree = _tree(tmp_path)
    p = _run(tree, MANIFEST)
    assert p.returncode == 0, p.stderr
    for rel in ("tool/test/guidance-ids.json", "explorer/glosses.yml"):
        assert (tree / rel).read_bytes() == (EVALS / rel).read_bytes(), rel


def test_a_section_you_wrote_is_listed_in_order_with_a_sentence(tmp_path):
    import yaml
    tree = _tree(tmp_path / "t")
    manifest = tmp_path / "m.yml"
    manifest.write_text('- id: my-own\n  heading: "Say \\"why\\": always"\n  file: agents-md/base.md\n'
                        "- id: git-practices\n  heading: Git practices\n", encoding="utf-8")
    for _ in range(2):   # the second run changes nothing
        assert _run(tree, manifest).returncode == 0
        assert json.loads((tree / "tool/test/guidance-ids.json").read_text()) == ["my-own", "git-practices"]
        text = (tree / "explorer/glosses.yml").read_text(encoding="utf-8")
        assert text.count("\nmy-own: ") == 1 and text.count("\ngit-practices: ") == 1
        assert yaml.safe_load(text)["my-own"] == 'Your own section: Say "why": always.'


@pytest.mark.parametrize("manifest", ["# no rows\n", None])
def test_a_manifest_that_lists_nothing_is_refused(tmp_path, manifest):
    tree = _tree(tmp_path / "t")
    path = tmp_path / "m.yml"
    if manifest is not None:
        path.write_text(manifest, encoding="utf-8")
    p = _run(tree, path)
    assert p.returncode == 1 and p.stderr.startswith("guidance_ids: ")
    assert (tree / "tool/test/guidance-ids.json").read_bytes() == (EVALS / "tool/test/guidance-ids.json").read_bytes()


def test_every_optional_section_has_a_description():
    import yaml
    described = yaml.safe_load((MANIFEST.parent / "descriptions.yml").read_text(encoding="utf-8"))["sections"]
    optional = {p.name for p in (KIT / "library" / "guidance").iterdir() if p.is_dir()}
    assert optional and optional - set(described) == set()


def test_the_delivery_canary_names_a_section_the_kit_always_ships():
    import yaml
    fixture = yaml.safe_load((EVALS / "evals/guidance/_delivery/fixture.yaml").read_text(encoding="utf-8"))
    assert fixture["section"] in {r["id"] for r in yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))}
