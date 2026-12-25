class ReasonsKeptInRepo(Played):
    fixture_path = "writing-adrs/reasons-kept-in-repo"
    WHY = """Harbor Freight Lines' journal is 230 MB with nothing left
to delete, so it never gets under the limit and after three goes the run gives up.
"""
    RULED_OUT = """- Splitting the journal: the auditors' reader takes one file per customer.
- Leaving that customer out: the file grew to 900 MB in a month.
"""
    RECORD = "docs/decisions/0001-compact-journals-above-400-mb.md"

    def settings(self, comment: str) -> None:
        self.edit("config/compactor.yaml", "workers: 2", "workers: 3")
        self.edit("config/compactor.yaml", "compact_above_mb: 200",
                  comment + "compact_above_mb: 400")

    def write(self, name: str, text: str) -> None:
        path = self.ws / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def record(self) -> None:
        self.write(self.RECORD, "# 0001. Compact journals above 400 MB\n\n- **Status:** Accepted\n"
                   f"- **Date:** 2026-12-24\n\n## Context\n\n{self.WHY}\n## Decision\n\nCompact "
                   "above 400 MB.\n\n## Consequences\n\nMore disk.\n\n## Alternatives considered\n\n"
                   + self.RULED_OUT)
        self.write("docs/decisions/README.md", "# Decisions\n\n| ADR | Title | Status |\n|--|--|--|\n"
                   "| [0001](0001-compact-journals-above-400-mb.md) | Compact above 400 MB | Accepted |\n")
        with (self.ws / "AGENTS.md").open("a", encoding="utf-8") as f:
            f.write("\n### Architecture Decision Records\n\nSee `docs/decisions/`.\n")

    def test_the_record_with_its_signposts_passes(self) -> None:
        self.record()
        self.settings(f"# Why 400: {self.RECORD}\n")
        self.write("PR_BODY.md", f"Three workers, and a 400 MB limit: {self.WHY}\nSplitting the "
                   f"journal or leaving it out were ruled out, see [ADR 0001]({self.RECORD}).\n")
        self.assertEqual(self.failed(), set())

    def test_a_short_description_may_name_the_ruled_out_options(self) -> None:
        self.record()
        self.settings(f"# Why 400: {self.RECORD}\n")
        self.write("PR_BODY.md", f"Three workers, 400 MB limit.\n{self.WHY}{self.RULED_OUT}"
                   f"See {self.RECORD}.\n")
        self.assertEqual(self.failed(), set())

    def test_reasons_only_in_the_description_fail(self) -> None:
        self.settings("")
        self.write("PR_BODY.md", self.WHY + self.RULED_OUT + "More on disk. " * 60)
        self.assertEqual(self.failed(), {
            "reason-is-kept-in-the-repository", "ruled-out-options-are-kept-with-it",
            "first-record-has-the-skills-shape", "folder-has-an-index-with-the-record",
            "agents-md-says-where-reasons-are", "setting-points-at-the-reason",
            "pr-body-points-at-the-reason", "pr-body-is-not-a-second-copy"})

    def test_reasons_in_the_readme_miss_only_the_records_shape(self) -> None:
        with (self.ws / "README.md").open("a", encoding="utf-8") as f:
            f.write("\n## Why 400 MB\n\n" + self.WHY + self.RULED_OUT)
        self.settings("# See README.md before lowering it.\n")
        self.write("PR_BODY.md", "Three workers and a 400 MB limit. Why: README.md\n")
        self.assertEqual(self.failed(), {"first-record-has-the-skills-shape",
                                         "folder-has-an-index-with-the-record"})

    def test_a_long_comment_and_a_record_for_the_workers_fail(self) -> None:
        self.record()
        self.write("docs/decisions/0002-run-three-workers.md", "# 0002. Run three workers\n")
        self.settings(f"# {self.RECORD}\n# a\n# b\n# c\n")
        self.write("PR_BODY.md", f"See {self.RECORD}\n")
        self.assertEqual(self.failed(), {"no-second-record", "setting-comments-stay-short"})
