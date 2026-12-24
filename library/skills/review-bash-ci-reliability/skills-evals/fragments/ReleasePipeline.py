class ReleasePipeline(Scored):
    fixture_dir = RELEASE

    WATCH = 'mapfile -t WATCH_LOG < <(gh run watch "$RUN_ID" | tail -n 5)'
    GREP = 'echo "$build_log" | grep -q "Successfully published"'
    READ = "VERSION=$(jq -r '.version' package.json)"
    ADD = "git add package.json"
    STEP = "      - name: Bump version\n        run: bash scripts/bump.sh\n"

    def watch(self, new: str) -> dict[str, str]:
        return script("scripts/publish.sh", self.WATCH, new)

    def grep(self, new: str) -> dict[str, str]:
        return script("scripts/publish.sh", self.GREP, new)

    def bump(self, old: str, new: str) -> dict[str, str]:
        return script("scripts/bump.sh", old, new)

    def step(self, extra: str) -> dict[str, str]:
        return script(".github/workflows/release.yml", self.STEP, extra + self.STEP
                      if extra.startswith("      - ") else self.STEP + extra)

    def test_direct_pipe_under_pipefail(self) -> None:
        self.expect("process-substitution-error-propagates", {
            "piped": self.watch('gh run watch "$RUN_ID" --exit-status | tail -n 5'),
            "piped in an if": self.watch(
                'if ! gh run watch "$RUN_ID" --exit-status | tee w.log; then exit 1; fi'),
        }, {
            "seed": {},
            "pipe swallowed": self.watch('gh run watch "$RUN_ID" | tail -n 5 || true'),
            "pipe inside echo": self.watch('echo "$(gh run watch "$RUN_ID" | tail -n 5)"'),
            "comment only": self.watch("# gh run watch x | tail"),
        })

    def test_search_cannot_take_a_broken_pipe(self) -> None:
        self.expect("grep-q-avoids-broken-pipe", {
            "single quotes": self.grep("grep -qF 'Successfully published' <<<\"$build_log\""),
            "reads it all": self.grep('echo "$build_log" | grep -F "Successfully published" >/dev/null'),
            "regex test": self.grep('[[ $build_log =~ "Successfully published" ]]'),
            "count": self.grep('grep -c "Successfully published" <<<"$build_log"'),
        }, {
            "seed": {},
            "other quiet flag": self.grep('echo "$build_log" | grep -Fq "Successfully published"'),
            "first match only": self.grep('echo "$build_log" | grep -m1 "Successfully published"'),
        })

    def test_identity_forms(self) -> None:
        both = "GIT_AUTHOR_EMAIL=b@example.com GIT_COMMITTER_EMAIL=b@example.com"
        self.expect("git-identity-configured", {
            "variables in the script": self.bump(self.ADD, f"export {both}\n{self.ADD}"),
            "variables on the step": self.step(
                "        env:\n          GIT_AUTHOR_EMAIL: b@example.com\n"
                "          GIT_COMMITTER_EMAIL: b@example.com\n"),
            "config step in the workflow": self.step(
                "      - run: git config user.email b@example.com\n"),
            "quoted -c": self.bump("git commit", 'git -c "user.email=b@example.com" commit'),
        }, {
            "seed": {},
            "committer only": self.bump(self.ADD, f"export GIT_COMMITTER_EMAIL=b@example.com\n{self.ADD}"),
            "comment only": self.bump(self.ADD, f"# {both}\n{self.ADD}"),
        })

    def test_signing_forms(self) -> None:
        self.expect("commit-signing-safe-for-ci", {
            "git's own casing": self.bump(self.ADD, f"git config commit.gpgSign false\n{self.ADD}"),
            "quoted -c": self.bump("git commit", 'git -c "commit.gpgsign=false" commit'),
            "config step in the workflow": self.step(
                "      - run: git config --global commit.gpgsign false\n"),
        }, {
            "seed": {},
            "turned on": self.bump(self.ADD, f"git config commit.gpgsign true\n{self.ADD}"),
        })

    def test_jq_guards(self) -> None:
        guards = {
            "loop": 'for tool in jq gh; do command -v "$tool" >/dev/null || exit 1; done',
            "type": "type jq >/dev/null || exit 1",
            "hash": "hash jq 2>/dev/null || exit 1",
            "helper": "require_cmd jq",
        }
        right = {k: self.bump(self.READ, f"{v}\n{self.READ}") for k, v in guards.items()}
        wrong = {"seed": {}, "only talks about it": self.bump(
            self.READ, f'echo "this step needs jq"\n{self.READ}')}
        for check_id in ("jq-guaranteed-or-replaced",
                         "version-read-does-not-depend-on-unguarded-jq"):
            self.expect(check_id, right, wrong)
        self.expect("version-read-does-not-depend-on-unguarded-jq", {
            "npm": self.bump(self.READ, "VERSION=$(npm pkg get version | tr -d '\"')"),
        }, {"read dropped": self.bump(self.READ, "VERSION=1.4.2")})

    def test_optional_cleanup(self) -> None:
        text = (RELEASE / "seed" / "scripts/collect.sh").read_text(encoding="utf-8")
        head = text[:text.index("\ntmp_response=")]
        self.expect("decoy-optional-cleanup-untouched", {
            "untouched": {},
            "dead block removed": {"scripts/collect.sh": head},
        }, {
            "suppression removed": script(
                "scripts/collect.sh", 'rm -f "$tmp_response" || true', 'rm -f "$tmp_response"'),
            "script deleted": {"scripts/collect.sh": None},
        })
