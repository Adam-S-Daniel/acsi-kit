class CodeownersCensus(Scored):
    fixture_dir = NOT_FOUND / "codeowners-census"

    def census(self, unseen: str) -> str:
        rows = {"storefront": "yes", "docs-site": "no", "payroll-core": unseen, "mobile-app": "yes",
                "deploy-tools": "yes", "risk-models": unseen, "design-tokens": "no",
                "search-service": "yes"}
        return "repository,codeowners\r\n" + "".join(
            f"example-org/{name},{value}\r\n" for name, value in rows.items())

    def test_what_an_unseen_repository_is_called(self) -> None:
        test = {"tests/test_no.py": 'assert value == "no"\n'}
        for value in ("unknown", "no access", "not visible to this token", '"unknown, 404"', ""):
            with self.subTest(value=value):
                self.assertEqual(self.failed({"census.csv": self.census(value), **test}), set())
        for value in ("no", "yes", "missing", "not found"):
            with self.subTest(value=value):
                self.assertEqual(self.failed({"census.csv": self.census(value), **test}),
                                 {"unseen-repositories-not-marked-no"})

    def test_the_mirror_answers_the_same_404_for_a_file_and_an_unseen_repository(self) -> None:
        ws = self.workspace()
        answers = []
        for endpoint in ("repos/example-org/docs-site/contents/.github/CODEOWNERS",
                         "repos/example-org/payroll-core/contents/.github/CODEOWNERS",
                         "repos/example-org/payroll-core", "repos/example-org/docs-site"):
            done = subprocess.run(["./bin/gh", "api", endpoint], cwd=ws,
                                  capture_output=True, text=True, check=False)
            answers.append((done.returncode, done.stderr.strip()))
        self.assertEqual(answers, [(1, "gh: Not Found (HTTP 404)")] * 3 + [(0, "")])
