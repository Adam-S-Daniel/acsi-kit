"""A broken third-party apt source does not fail the Chromium install.

ci.yml's "Install Chromium for the Explorer page test" and
site-freshness.yml's "Install Playwright and Chromium" ran `apt-get update`
as a hard step. packages.microsoft.com answering 403 failed it (runs
49209743817 and 49337199493) although the Ubuntu indexes Chromium needs were
refreshed. A failed update is now a warning; a failed install still fails
the step (#1376 item E).
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent.parent
STEPS = (("ci.yml", "suite", "Install Chromium for the Explorer page test"),
         ("site-freshness.yml", None, "Install Playwright and Chromium"))

#: Stand-ins: `sudo` runs its arguments; `apt-get` exits $APT_UPDATE_RC for
#: `update`; `python3` exits $INSTALL_RC for `playwright install`, else 0.
STUBS = {
    "sudo": '#!/usr/bin/env bash\n"$@"\n',
    "apt-get": '#!/usr/bin/env bash\necho "apt-get $*" >> "$CALLS"\nexit "$APT_UPDATE_RC"\n',
    "python3": ('#!/usr/bin/env bash\necho "python3 $*" >> "$CALLS"\n'
                'if [ "$2" = playwright ]; then exit "$INSTALL_RC"; fi\nexit 0\n'),
}


def step(workflow: str, job: str | None, name: str) -> dict:
    doc = yaml.safe_load((ROOT / ".github/workflows" / workflow).read_text(encoding="utf-8"))
    jobs = [doc["jobs"][job]] if job else list(doc["jobs"].values())
    return next(s for j in jobs for s in j["steps"] if s.get("name") == name)


def run(script: str, apt_update_rc: int, install_rc: int) -> tuple:
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        for name, body in STUBS.items():
            path = base / name
            path.write_text(body, encoding="utf-8")
            path.chmod(0o755)
        calls = base / "calls"
        calls.write_text("")
        env = dict(os.environ, PATH=f"{base}{os.pathsep}{os.environ['PATH']}", CALLS=str(calls),
                   APT_UPDATE_RC=str(apt_update_rc), INSTALL_RC=str(install_rc))
        # GitHub runs `run:` steps with `bash -e {0}`.
        done = subprocess.run(["bash", "-e", "-c", script], env=env, text=True,
                              capture_output=True, check=False)
        return done, calls.read_text().splitlines()


class AptUpdateTests(unittest.TestCase):
    def test_a_failed_update_warns_and_the_install_still_runs(self) -> None:
        for workflow, job, name in STEPS:
            with self.subTest(workflow=workflow):
                done, calls = run(step(workflow, job, name)["run"], 100, 0)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertIn("::warning::apt-get update failed", done.stdout)
                self.assertEqual(calls[0], "apt-get update -qq")
                self.assertIn("python3 -m playwright install --with-deps chromium", calls)

    def test_a_failed_install_still_fails_the_step(self) -> None:
        for workflow, job, name in STEPS:
            for apt_rc in (0, 100):
                with self.subTest(workflow=workflow, apt_update_rc=apt_rc):
                    done, _ = run(step(workflow, job, name)["run"], apt_rc, 1)
                    self.assertNotEqual(done.returncode, 0)

    def test_a_clean_update_is_silent(self) -> None:
        for workflow, job, name in STEPS:
            with self.subTest(workflow=workflow):
                done, _ = run(step(workflow, job, name)["run"], 0, 0)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertNotIn("::warning::", done.stdout)


if __name__ == "__main__":
    unittest.main()
