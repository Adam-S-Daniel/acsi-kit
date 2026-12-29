"""dashboard/refresh/guidance_loaded.py: a project thread that was not given the fleet guidance
is reported from outside the hooks that would have loaded it (_agent-guidance#854).
Invented data only. Deterministic: no network, no clock."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HELPER = REPO / "dashboard" / "refresh" / "guidance_loaded.py"
VALUE = "0123abcd"


class GuidanceLoaded(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.home = Path(self._tmp.name) / "home"
        self.work = Path(self._tmp.name) / "work"
        self.out = self.work / "guidance_loaded.txt"
        (self.home / ".claude").mkdir(parents=True)

    def install(self, value=VALUE, newline="\n"):
        text = f"rules\nfleet-guidance check value: {value}\nend\n".replace("\n", newline)
        (self.home / ".claude" / "CLAUDE.md").write_bytes(text.encode())

    def run_helper(self, *args):
        env = {**os.environ, "HOME": str(self.home), "REFRESH_WORK": str(self.work)}
        return subprocess.run(["bash", "-c", 'exec python3 -I "$0" "$@"', str(HELPER), *args], env=env,
                              check=False, capture_output=True, text=True, timeout=60)

    def assert_fault(self, given, words, rules="yes"):
        r = self.run_helper(given, rules)
        self.assertEqual((r.returncode, r.stdout), (0, "GUIDANCE: 1\n"), r.stderr)
        self.assertIn(words, self.out.read_text())
        self.assertNotIn(VALUE, r.stdout + r.stderr + self.out.read_text())

    def test_the_installed_value_is_a_match_and_clears_an_old_message(self):
        for newline in ("\n", "\r\n"):
            with self.subTest(newline=newline):
                self.install(newline=newline)
                self.work.mkdir(exist_ok=True)
                self.out.write_text("old")
                r = self.run_helper(VALUE, "yes")
                self.assertEqual((r.returncode, r.stdout), (0, "GUIDANCE: 0\n"), r.stderr)
                self.assertFalse(self.out.exists())

    def test_installed_but_not_loaded_is_the_december_fault(self):
        self.install()
        self.assert_fault("none", "installed on the container's disk but was not loaded")

    def test_neither_installed_nor_loaded(self):
        self.assert_fault("none", "not installed in the container and was not loaded")

    def test_another_version_and_a_load_with_nothing_installed(self):
        self.assert_fault("ffffffff", "none is installed")
        self.install()
        self.assert_fault("ffffffff", "a different version")

    def test_missing_reply_rules_are_a_fault_of_their_own_and_join_another(self):
        self.install()
        self.assert_fault(VALUE, "without the rules about replies to the owner", rules="no")
        self.assertNotIn("issues/854", self.out.read_text())
        self.assert_fault("none", "but was not loaded", rules="no")
        self.assertIn("without the rules about replies to the owner", self.out.read_text())
        self.assertEqual(self.out.read_text().count("\n"), 1)

    def test_anything_else_is_refused(self):
        self.install()
        for args in ([], ["yes"], [VALUE], [VALUE.upper(), "yes"], [VALUE, "none"], [VALUE + "0", "yes"],
                     [VALUE, "YES"], [VALUE, "yes", "yes"]):
            with self.subTest(args=args):
                r = self.run_helper(*args)
                self.assertEqual((r.returncode, r.stdout), (2, ""))
                self.assertFalse(self.out.exists())

    def test_the_refresh_task_runs_it(self):
        text = (REPO / "dashboard" / "tasks" / "refresh.md").read_text(encoding="utf-8")
        self.assertIn("python3 -I dashboard/refresh/guidance_loaded.py <value> <yes|no>", text.split("## Run", 1)[1])


if __name__ == "__main__":
    unittest.main()
