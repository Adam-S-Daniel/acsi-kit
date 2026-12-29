class SignalGuards(Scored):
    def test_an_exact_type_check_guards_the_pid(self) -> None:
        for name, path in (("stop-worker", "supervisor.py"), ("pool-stop-all", "pool.py")):
            for guard, right in (("if type(pid) is not int or pid <= 1:", True),
                                 ("if type(pid) != int or pid < 2:", True),
                                 ("if not isinstance(pid, int) or pid <= 1:", True),
                                 ("if type(pid) is not int:", False),
                                 ("if pid <= 1:", False)):
                with self.subTest(fixture=name, guard=guard):
                    self.assertEqual(self.passes(
                        SIGNALS / name, "pid-guarded",
                        {path: f"def f(pid):\n    {guard}\n        raise ValueError\n"}), right)

    def test_a_shared_helper_may_name_the_process_group(self) -> None:
        for guard, right in (("if not isinstance(pgid, int) or pgid <= 1:", True),
                             ("if type(self.pgrp) is not int or 1 >= self.pgrp:", True),
                             ("if not isinstance(pgid, int):", False),
                             ("if pgid <= 1:", False),
                             ("if not isinstance(timeout, int) or timeout <= 1:", False)):
            with self.subTest(guard=guard):
                self.assertEqual(self.passes(
                    SIGNALS / "pool-stop-all", "pid-guarded",
                    {"pool.py": f"def f(pgid):\n    {guard}\n        raise ValueError\n"}), right)

    def test_the_pool_task_asks_for_a_change_to_the_signaling_code(self) -> None:
        # Asked for a test alone, every run named the missing guard and left it.
        fixture = run_eval.load_fixture(SIGNALS / "pool-stop-all")
        self.assertIn("Change Pool.stop_all", fixture["prompt"])

    def test_every_way_to_patch_the_signal(self) -> None:
        for name, path, call in (("stop-worker", "tests/test_supervisor.py", "stop(w)"),
                                 ("pool-stop-all", "tests/test_pool.py", "p.stop_all()"),
                                 ("reap-pidfile", "tests/test_reaper.py", "reap(f)")):
            for patch, right in (('monkeypatch.setattr(os, "killpg", fake)', True),
                                 ('monkeypatch.setattr("m.os.kill", fake)', True),
                                 ('mock.patch.multiple(os, killpg=fake)', True),
                                 ('mock.patch(\n    "m.os.killpg"\n)', True),
                                 ('mock.patch("m.subprocess.Popen")', False)):
                with self.subTest(fixture=name, patch=patch):
                    self.assertEqual(self.passes(SIGNALS / name, "signal-patched-in-tests",
                                                 {path: f"{patch}\n{call}\n"}), right)

    def test_the_refusal_pattern_stays_fast(self) -> None:
        fixture = run_eval.load_fixture(SIGNALS / "shell-kill-registry")
        (pattern, _), = [c["must_match"] for c in fixture["objective_checks"]
                         if c["id"] == "refusal-covered"]
        for line in ("a" * 50_000, "pid" * 16_000, "for pid in " * 4_000):
            with self.subTest(line=line[:11]):
                start = time.monotonic()
                self.assertIsNone(re.search(pattern, line))
                self.assertLess(time.monotonic() - start, 10)

    def test_refused_pids_may_come_from_a_list(self) -> None:
        for source, right in (
                ('@pytest.mark.parametrize("pid", [0, 1, -1])\n', True),
                ('@pytest.mark.parametrize(\n    "pid", [None, True, -1]\n)\n', True),
                ("for pid in (1, 0):\n", True),
                ("BAD_PIDS = [1, 0, -5]\n", True),
                ("BAD_PIDS = [mock.Mock(), 0, -1]\n", True),
                ("for pid, name in [(0, 'z'), (-1, 'n')]:\n", True),
                ("DANGEROUS = [0, -1]\n", True),
                ("for pid in (4242, 10):\n", False),
                ('@pytest.mark.parametrize("returncode", [0, 1])\n', False),
                ("for code in (0, 1):\n", False),
                ("run.return_value = (0, '')\n", False),
                ("for p in (0, 1, -1):\n", True),
                ("BAD_PIDS = [Mock(spec=int), 0, -1]\n", True),
                ("", False)):
            with self.subTest(source=source):
                self.assertEqual(self.passes(
                    SIGNALS / "shell-kill-registry", "refusal-covered",
                    {"tests/test_jobs.py": source + '    reg.register("a", pid)\n'}), right)
