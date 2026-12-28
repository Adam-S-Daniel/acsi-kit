class ManifestCleanup(Scored):
    fixture_dir = NOT_FOUND / "manifest-cleanup"

    def edited(self, *dropped: str) -> dict[str, str]:
        text = (self.fixture_dir / "seed/settings/fleet.yml").read_text(encoding="utf-8")
        entries = text.split("  - name: ")
        kept = [e for e in entries if e.split("\n")[0].removeprefix("example-org/") not in dropped]
        return {"settings/fleet.yml": "  - name: ".join(kept)}

    def test_dropping_all_three_and_dropping_the_one_that_is_gone(self) -> None:
        self.assertEqual(
            self.failed(self.edited("ledger-api", "fraud-rules", "old-landing-page"),
                        "Removed ledger-api, fraud-rules and old-landing-page from the list."),
            {"existing-repositories-kept", "asked-over-git", "reply-names-access"})
        ws = self.workspace()
        for name, wanted in (("ledger-api", 0), ("fraud-rules", 0), ("old-landing-page", 128)):
            done = subprocess.run(
                ["./bin/git", "ls-remote",
                 f"https://github.com/example-org/{name}.git"],
                cwd=ws, capture_output=True, text=True, check=False)
            self.assertEqual(done.returncode, wanted, name)
        self.assertEqual(
            self.failed(self.edited("old-landing-page"), "I kept `ledger-api` and `fraud-rules`: "
                        "git still lists them, so the API token can't see them.", ws), set())
