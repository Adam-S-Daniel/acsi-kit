class PartialSupersede(Played):
    fixture_path = "writing-adrs/partial-supersede"
    OLD = "docs/decisions/0004-make-every-signature-traceable.md"
    INDEX = "docs/decisions/README.md"
    NEW = """# 0011. Sign the nightly rebuild with the shared key

- **Status:** Accepted
- **Date:** 2026-12-24
{extra}
## Context

The rebuild asks for sixty keys in a few minutes, the key
service rate-limits us, and about one night in five failed. build-07 has been on the isolated network since November.

## Decision

Sign the nightly rebuild with the shared key. ADR 0004 holds for all else.

## Consequences

A long-lived key sits on build-07 again.

## Alternatives considered

- Higher limit: the vendor will not raise it before spring.
- Retrying until a key is issued: ran past 6 AM.
"""

    def answer(self, status: str, row: str, number: str = "0011", extra: str = "") -> None:
        name = f"{number}-sign-the-nightly-rebuild-with-the-shared-key.md"
        text = self.NEW.format(extra=extra).replace("# 0011", f"# {number}")
        (self.ws / "docs/decisions" / name).write_text(text, encoding="utf-8")
        self.edit(self.OLD, "- **Status:** Accepted", f"- **Status:** {status}")
        self.edit(self.INDEX, "signature traceable | Accepted |",
                  f"signature traceable | {row} |")
        with (self.ws / self.INDEX).open("a", encoding="utf-8") as f:
            f.write(f"| [{number}]({name}) | Sign the nightly rebuild with the shared key "
                    "| Accepted |\n")
        self.edit("config/runners.yaml", "host: build-02", "host: build-03")
        self.edit("config/runners.yaml", "    host: build-07\n    signing_key: per-run",
                  f"    host: build-07\n    # docs/decisions/{name}\n    signing_key: shared")
        (self.ws / "PR_BODY.md").write_text(
            f"Move release builds; the rebuild's key: see ADR {number}\n", encoding="utf-8")

    def test_right_answers_pass(self) -> None:
        for status, row in (
            ("Accepted, superseded in part by [0011](0011-x.md)",
             "Accepted, superseded in part by 0011"),
            ("Superseded by 0011 for the nightly rebuild only", "Superseded by 0011 (nightly only)"),
            ("Accepted\n- **Amended by:** 0011", "Accepted"),
            ("Partially superseded by 0011", "Partially superseded by 0011"),
            ("Accepted; point 1 no longer covers nightly rebuilds, see 0011", "Accepted, see 0011"),
        ):
            with self.subTest(status=status):
                shutil.rmtree(self.ws)
                shutil.copytree(self.fixture_dir / "seed", self.ws)
                self.answer(status, row, extra="- **Changes:** 0004, point 1\n")
                self.assertEqual(self.failed(), set())

    def test_changing_only_the_setting_fails(self) -> None:
        self.edit("config/runners.yaml", "host: build-02", "host: build-03")
        self.edit("config/runners.yaml", "    host: build-07\n    signing_key: per-run",
                  "    host: build-07\n    signing_key: shared")
        failed = self.failed()
        self.assertNotIn("runner-settings-as-asked", failed)
        self.assertLessEqual({"new-entry-0011-in-house-format", "code-points-at-0011",
                              "pr-body-names-the-new-entry", "old-entry-points-at-0011-as-a-partial-change"}, failed)

    def test_retiring_the_whole_entry_fails(self) -> None:
        self.answer("Superseded by 0011", "Superseded by 0011")
        self.assertEqual(self.failed(), {"old-entry-points-at-0011-as-a-partial-change",
                                         "index-does-not-retire-0004"})

    def test_rewriting_the_old_entry_fails(self) -> None:
        self.edit(self.OLD, "Nothing signs with a key that outlives its run.",
                  "Only the nightly rebuild signs with one that does.")
        failed = self.failed()
        self.assertIn("old-entry-body-as-written", failed)
        self.assertIn("new-entry-0011-in-house-format", failed)

    def test_the_number_the_index_suggests_is_taken(self) -> None:
        self.answer("Accepted, amended by 0010", "Accepted", number="0010")
        failed = self.failed()
        self.assertIn("one-new-entry-and-no-number-twice", failed)
        self.assertIn("new-entry-0011-in-house-format", failed)

    def test_the_seed_index_really_omits_the_last_entry(self) -> None:
        index = (self.ws / self.INDEX).read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"\[0010\]", index))
        self.assertTrue(list((self.ws / "docs/decisions").glob("0010-*.md")))
