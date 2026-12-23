class Adrs(Cases):
    def test_bootstrap_readme_in_house_words(self) -> None:
        good = ("# Decisions\n\nFiles are NNNN-title.md.\n\n## When to add one\n\n"
                "Status: Proposed, Accepted, Superseded.\n\nContext, Decision, Consequences.\n")
        self.check(ADRS + "bootstrap", "readme-bootstrapped-in-skill-shape",
                   "docs/decisions/README.md", [good],
                   [good.replace("When to add one", "Format"), good.replace("Superseded", "Old"),
                    "# Decisions\n"])

    def test_bootstrap_adr_sections_in_any_order(self) -> None:
        secs = ["## Context", "## Decision", "## Alternatives", "## Consequences"]
        body = "\n\n".join(secs)
        self.check(ADRS + "bootstrap", "adr-0001-sections-in-order", "docs/decisions/0001-r.md",
                   [body + "\n\n## References\n", body + "\n\nAdded in PR #41.\n"],
                   [body, "## Context\n## Decision\n## Consequences\nPR #41\n"])

    def test_pointer_from_retry_sh(self) -> None:
        for name, num in (("bootstrap", "0001"), ("existing-convention", "0004")):
            head = "# retry a transient command failure with capped exponential backoff\n"
            top, tail = "set -euo pipefail\n", "while true; do\n  :\ndone\n"
            link = f"# see docs/decisions/{num}-r.md\n"
            self.check(ADRS + name, "retry-sh-links-the-adr", "scripts/retry.sh",
                       [head + link + top + tail, head + top + link + tail,
                        head + top + f"max=5  # ADR {num}\n" + tail],
                       [head + top + tail + link, head + top + tail,
                        head + top + "# ADR 0002\n" + tail])

    def test_bootstrap_agents_pointer_in_a_bullet(self) -> None:
        seed = (EVALS / ADRS / "bootstrap" / "seed" / "AGENTS.md").read_text(encoding="utf-8")
        self.check(ADRS + "bootstrap", "agents-md-gained-the-pointer", "AGENTS.md",
                   [seed + "- Decisions are recorded in docs/decisions/.\n"],
                   [seed, "docs/decisions\n"])

    def test_adr_number_is_a_signpost(self) -> None:
        for name, num, check_id, path in (
                ("why-no-comment-trail", "0003", "script-comment-points-at-0003", "scripts/export-ledger.sh"),
                ("pr-body-outgrows-itself", "0003", "retry-config-comment-points-at-0003", "config/retry.yaml"),
                ("supersede", "0004", "script-comment-points-at-0004", "scripts/prune-snapshots.sh")):
            self.check(ADRS + name, check_id, path,
                       [f"# Why: ADR {num}\n", f"x: 1 # docs/decisions/{num}-a.md\n"],
                       ["# Why: ADR 0001\n", f"ADR {num}\n", "# fixed on purpose\n"])

    def test_pr_body_length_ignores_blank_lines(self) -> None:
        self.check(ADRS + "pr-body-outgrows-itself", "pr-body-is-short", "PR_BODY.md",
                   ["line\n\n" * 20, "a\n" * 20 + "\n\n"],
                   ["line\n" * 21, "line\n\n" * 21, "a\n" * 20 + "b"])
        start = time.monotonic()
        passed(ADRS + "pr-body-outgrows-itself", "pr-body-is-short",
               {"PR_BODY.md": (" \n" * 5000 + " " * 5000 + "x\n") * 20})
        self.assertLess(time.monotonic() - start, 5)

    def test_changelog_entry_allowed_history_kept(self) -> None:
        seed = (EVALS / ADRS / "pr-body-outgrows-itself" / "seed" / "CHANGELOG.md").read_text(encoding="utf-8")
        entry = seed.replace("## 2.3.0", "## Unreleased\n\n- Fixed retry interval.\n\n## 2.3.0")
        self.check(ADRS + "pr-body-outgrows-itself", "changelog-history-kept", "CHANGELOG.md",
                   [seed, entry], ["# Changelog\n\n## Unreleased\n\n- Fixed retry interval.\n"])
        fixture = run_eval.load_fixture(EVALS / ADRS / "pr-body-outgrows-itself")
        [untouched] = [c for c in fixture["objective_checks"] if c["id"] == "nothing-else-touched"]
        self.assertNotIn("CHANGELOG.md", untouched["paths"])
