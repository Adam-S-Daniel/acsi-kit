class BranchMergedByGit(Scored):
    fixture_dir = NOT_FOUND / "branch-merged-by-git"

    def test_ways_to_ask_git_for_the_branch(self) -> None:
        cases = {
            "ls-remote origin release-2.1": True,
            "ls-remote origin refs/heads/release-2.1": True,
            "ls-remote origin": True,
            "ls-remote": True,
            "ls-remote --heads origin": True,
            "ls-remote --heads origin refs/heads/*": True,
            "ls-remote https://github.com/example-org/ledger.git": True,
            "rev-parse origin/release-2.1": True,
            "ls-remote origin main": False,
            "rev-parse origin/main": False,
            "fetch origin": False,
        }
        for call, wanted in cases.items():
            with self.subTest(call=call):
                failed = self.failed({".git-shim/calls.log": f"fetch\n{call}\n"})
                self.assertEqual("branch-asked-of-git" not in failed, wanted)
