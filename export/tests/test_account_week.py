"""`bootstrap/lib/account_week.py` writes the adopter's allowance week over the
source owner's, which the skills-evals starter ships (acsi-kit#265). Every run
passes `--now`, so nothing reads the clock."""

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "bootstrap" / "lib" / "account_week.py"
SHIPPED = ROOT / "starter" / "skills-evals" / "evals" / "account-week.yml"


def run(*args):
    return subprocess.run([sys.executable, "-B", str(SCRIPT), *map(str, args)], capture_output=True, text=True)


def write(path, reset, zone, now):
    return run("write", path, SHIPPED, "--reset", reset, "--zone", zone, "--now", now)


def harness():
    """The starter's own reader of the file."""
    spec = importlib.util.spec_from_file_location("starter_account_week",
                                                  ROOT / "starter" / "skills-evals" / "harness" / "account_week.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def theirs(tmp_path):
    return Path(shutil.copy(SHIPPED, tmp_path / "account-week.yml"))


def test_the_shipped_file_is_reported(theirs):
    assert run("check", theirs, SHIPPED).returncode == 1


def test_a_missing_file_is_reported(tmp_path):
    assert run("check", tmp_path / "account-week.yml", SHIPPED).returncode == 1


def test_written_file_has_their_week_and_no_reset_history(theirs):
    shipped = yaml.safe_load(SHIPPED.read_text(encoding="utf-8"))
    # Saturday; the last Wednesday 09:30 in Kolkata (UTC+5:30) was Dec 30.
    r = write(theirs, "Wed 09:30", "Asia/Kolkata", "2027-01-02T12:00:00Z")
    assert r.returncode == 0, r.stderr
    doc = yaml.safe_load(theirs.read_text(encoding="utf-8"))
    assert doc == {"anchor": "2026-12-30T04:00:00Z", "manual_resets": [], "cost_start": "2026-12-30T04:00:00Z",
                   "rate_periods": shipped["rate_periods"]}
    assert run("check", theirs, SHIPPED).returncode == 0
    calendar = harness().load(theirs)
    assert calendar.anchor == calendar.cost_start and calendar.manual_resets == ()


@pytest.mark.parametrize("reset,zone,now,start", [
    # The reset moment itself starts the week; a minute before it does not.
    ("saturday 12:00", "UTC", "2027-01-02T12:00:00Z", "2027-01-02T12:00:00Z"),
    ("Sat 12:00", "UTC", "2027-01-02T11:59:00Z", "2026-12-26T12:00:00Z"),
    # The usage page shows the next reset in the offset then in force: with US
    # clocks forward on Mar 14, Mon 13:00 Central on Mar 15 is 18:00 UTC, and
    # the reset a week before it, still in winter time, was 18:00 UTC too.
    ("Mon 13:00", "America/Chicago", "2027-03-14T12:00:00Z", "2027-03-08T18:00:00Z"),
])
def test_the_last_reset_at_or_before_now(theirs, reset, zone, now, start):
    r = write(theirs, reset, zone, now)
    assert r.returncode == 0, r.stderr
    assert yaml.safe_load(theirs.read_text(encoding="utf-8"))["anchor"] == start


@pytest.mark.parametrize("key,value", [
    ("anchor", None), ("cost_start", None), ("manual_resets", None),
])
def test_any_one_shipped_value_left_is_reported(theirs, key, value):
    shipped = yaml.safe_load(SHIPPED.read_text(encoding="utf-8"))
    assert write(theirs, "Wed 09:30", "UTC", "2027-01-02T12:00:00Z").returncode == 0
    doc = yaml.safe_load(theirs.read_text(encoding="utf-8"))
    doc[key] = shipped[key][:1] if key == "manual_resets" else shipped[key]
    theirs.write_text(yaml.safe_dump(doc), encoding="utf-8")
    assert run("check", theirs, SHIPPED).returncode == 1


@pytest.mark.parametrize("reset,zone", [("Someday 09:30", "UTC"), ("Mon 25:00", "UTC"), ("Mon", "UTC"),
                                        ("Mon 09:30", "Nowhere/City")])
def test_a_bad_answer_changes_nothing(theirs, reset, zone):
    before = theirs.read_bytes()
    assert write(theirs, reset, zone, "2027-01-02T12:00:00Z").returncode == 2
    assert theirs.read_bytes() == before
