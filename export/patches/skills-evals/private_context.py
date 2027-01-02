"""Skip the context repos a workflow's own token cannot read.

The source owner's repo-settings and wsl-automation are public. The kit makes
repo-settings private for every adopter (bootstrap/create-repos.sh), and
wsl-automation may be private on a paid plan. Three workflows check both out
with skills-evals' job token, which reads no other private repo, so the
checkout failed the job: explorer-data.yml never published
explorer/latest.json. Each now asks first, without credentials, and skips a
repo that is not public. What needs it reads "unknown" (the explorer's
context-drift count) or is skipped with a reason (contextualize and re-pin),
which the scripts already do for a repo with no --context-repo. Asking
without credentials also keeps a private repo's name off the public page:
explorer_data.py takes every --context-repo as public.
"""

from pathlib import Path

REPOS = (("repo-settings", "repo_settings"), ("wsl-automation", "wsl_automation"))
WF = ".github/workflows/"

CHECK = """\
      - name: See which context repositories are public
        # A private one is skipped, not an error: this job's token reads no
        # other private repository. Asked without credentials.
        id: public{cond}
        run: |
          set -uo pipefail
          for name in repo-settings wsl-automation; do
            if GIT_TERMINAL_PROMPT=0 git ls-remote --quiet "https://github.com/example-adopter/$name.git" HEAD > /dev/null 2>&1; then
              echo "${{name//-/_}}=true" >> "$GITHUB_OUTPUT"
            else
              echo "::notice title=$name::not public, so this run goes on without it; what needs it stays unknown or is skipped"
            fi
          done

"""


def _edit(root: Path, name: str, edits: list) -> None:
    path = root / WF / name
    text = path.read_text(encoding="utf-8")
    for old, new, count in edits:
        if text.count(old) != count:
            raise SystemExit(f"private_context: {name}: {text.count(old)} of {old!r}, expected {count}")
        text = text.replace(old, new)
    path.write_text(text, encoding="utf-8")


def apply(root: Path, ctx) -> None:
    uses = "        uses: actions/checkout@"

    # explorer-data.yml: no `if` on these checkouts in the source.
    edits = [("      - name: Check out repo-settings\n",
              CHECK.format(cond="") + "      - name: Check out repo-settings\n", 1)]
    flags = ""
    for repo, out in REPOS:
        edits.append((f"      - name: Check out {repo}\n{uses}",
                      f"      - name: Check out {repo}\n"
                      f"        if: steps.public.outputs.{out} == 'true'\n{uses}", 1))
        flag = f'--context-repo "example-adopter/{repo}=$GITHUB_WORKSPACE/context-{repo}"'
        edits.append((f"            {flag} \\\n", "", 1))
        flags += (f'          if [ -d "$GITHUB_WORKSPACE/context-{repo}/.git" ]; then\n'
                  f"            contexts+=( {flag} )\n          fi\n")
    edits.append(("          python3 scripts/explorer_data.py \\\n",
                  "          contexts=()\n" + flags + "          python3 scripts/explorer_data.py \\\n", 1))
    edits.append(('            --fire-runs "$RUNNER_TEMP/fire-runs.json" \\\n',
                  '            "${contexts[@]}" \\\n            --fire-runs "$RUNNER_TEMP/fire-runs.json" \\\n', 1))
    _edit(root, "explorer-data.yml", edits)

    # routine-fixture-supply.yml: each step already waits on the on-demand switch.
    idle = "        if: steps.switch.outputs.idle == 'false'\n"
    edits = [(f"      - name: Check out wsl-automation\n{idle}",
              CHECK.format(cond="\n" + idle.rstrip("\n")).removesuffix("\n")
              + f"      - name: Check out wsl-automation\n{idle}", 1)]
    for repo, out in REPOS:
        edits.append((f"      - name: Check out {repo}\n{idle}",
                      f"      - name: Check out {repo}\n"
                      f"        if: steps.switch.outputs.idle == 'false' && (steps.public.outputs.{out} == 'true')\n", 1))
    edits.append(('            args+=(--context-repo "example-adopter/${repo}=ctx/${repo}")\n',
                  '            [ -d "ctx/${repo}/.git" ] || continue  # not public: skipped above\n'
                  '            args+=(--context-repo "example-adopter/${repo}=ctx/${repo}")\n', 2))
    _edit(root, "routine-fixture-supply.yml", edits)

    # eval.yml: nothing reads the two checkouts today.
    edits = [("      - name: Check out repo-settings (in-place context)\n",
              CHECK.format(cond="") + "      - name: Check out repo-settings (in-place context)\n", 1)]
    for repo, out in REPOS:
        edits.append((f"      - name: Check out {repo} (in-place context)\n",
                      f"      - name: Check out {repo} (in-place context)\n"
                      f"        if: steps.public.outputs.{out} == 'true'\n", 1))
    _edit(root, "eval.yml", edits)
