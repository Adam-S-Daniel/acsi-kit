"""Approximate weekly-allowance points from a run's token counts by type.

The one adapter between this repo and the vendored usage-weights package
(`vendor/usage_weights/`). `evals/usage-weights.lock` names the release and the
weight tables this checkout accepts; this module reads it, checks every
vendored file against its sha256, loads each table once, and prices the token
counts `harness/run_eval.py` records per role (`usage.measured.<role>`:
`models` per model id, and the 5-minute/1-hour cache-write split in
`cache_creation`).

A table is chosen by time (skills-evals#1274, section 4.2): the vendored
`data/index.json` lists the tables in order of `effective`, and this module's
view of it holds only the ids the lock accepts. There are two ways to price,
and a caller says which it wants by the table id it passes (`table_id`):

  * *As charged*: `charged_table(instant)`, the table in force when the work
    happened (a run's fire time). Everything that reports spend by week, and
    the guard's window, price this way, so a table added later never changes
    an earlier week.
  * *Current*: `current_table(now)`, the newest accepted table whose
    `effective` has passed (no `table_id`: the same, read at the clock). Everything
    that looks forward or compares across weeks (the guard's mean fire cost, the
    planner, the forecast, cost per verdict, the value score) prices this way.

With one table in the index the two are the same. A role priced from its
dollars uses the rate of the table that prices it (`rate_for`): the caller's
`legacy_usd_per_point` for the newest accepted table, whose rate
`evals/budget.yml` holds (a test ties the two), the index's own rate for an
older one, so an earlier week keeps its figures when a later table changes the
rate.

A point is 1% of the account's own weekly allowance on one meter. The
vendored table was measured on one Ultra account, so it gives Ultra points;
`scale` (`harness/budget.py` `ALLOWANCE_SCALE`, read from the budget's
`allowance_scale`) converts them to points of the plan's own week and
multiplies every points figure returned. Everything here is in points;
`evals/budget.yml` values are fractions of the week, so a caller divides by
100. Nothing is rounded.

The 5-minute/1-hour split is recorded per role, not per model (the CLI reports
it for the main loop only), so it is applied only when one model made the
role's calls; with more than one, the cache writes are priced unsplit (the
5-minute weight with the wider range of both, the package's rule).

A role whose token counts are missing (a result without `modelUsage`, or a
summary from before tokens were kept) is priced from its dollars at
`evals/budget.yml` `legacy_usd_per_point`, and the estimate says so
(`complete` false, `legacy_usd`). With neither, the role is `unpriced` and a
caller falls back to whatever it did before.
"""

from __future__ import annotations

import functools
import hashlib
import json
import math
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LOCK = ROOT / "evals" / "usage-weights.lock"
VENDOR = ROOT / "vendor"
ROLES = ("agent", "judge", "guard")
#: The meters an estimate reports: the all-models weekly meter, which the
#: budget is held to, and the Fable weekly meter, which judge calls on Fable
#: also move (reported only; no cap reads it).
METERS = ("all_models", "fable")
#: `_role_usage` token names, as the package's token types.
TOKEN_NAMES = (("input_tokens", "input"), ("output_tokens", "output"),
               ("cache_read_input_tokens", "cache_read"))
CACHE_TOTAL = "cache_creation_input_tokens"
CACHE_SPLIT = (("ephemeral_5m_input_tokens", "cache_write_5m"),
               ("ephemeral_1h_input_tokens", "cache_write_1h"))
LOCK_KEYS = ("repo", "commit", "tag", "tables", "files")
COMMIT = re.compile(r"[0-9a-f]{40}")


class LockError(ValueError):
    """The lock file is missing, malformed, or a vendored file does not match it."""


def _number(value) -> bool:
    return (not isinstance(value, bool) and isinstance(value, (int, float))
            and math.isfinite(value) and value >= 0)


def read_lock(path: Path | None = None, vendor: Path | None = None) -> dict:
    """The validated lock: every vendored file present with the recorded
    sha256 and nothing vendored that the lock does not name."""
    path = Path(path) if path is not None else DEFAULT_LOCK
    vendor = Path(vendor) if vendor is not None else VENDOR
    try:
        lock = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise LockError(f"{path.name} is missing: it names the usage-weights "
                        "release and weight table every allowance estimate uses, "
                        "and there is no default") from None
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as error:
        raise LockError(f"{path.name} could not be read: {type(error).__name__}") from None
    if not isinstance(lock, dict) or sorted(lock) != sorted(LOCK_KEYS):
        raise LockError(f"{path.name} must have exactly the keys {list(LOCK_KEYS)}")
    if not isinstance(lock["repo"], str) or lock["repo"].count("/") != 1:
        raise LockError(f"{path.name} `repo` must name the source repository as owner/name")
    if not isinstance(lock["commit"], str) or not COMMIT.fullmatch(lock["commit"]):
        raise LockError(f"{path.name} `commit` must be the release's full 40-hex commit")
    if lock["tag"] is not None and not isinstance(lock["tag"], str):
        raise LockError(f"{path.name} `tag` must be the release tag or null")
    tables = lock["tables"]
    if not isinstance(tables, list) or not tables or len(set(map(str, tables))) != len(tables) \
            or any(not isinstance(t, str) or not t or "/" in t or "\\" in t for t in tables):
        raise LockError(f"{path.name} `tables` must list the accepted weight table ids, "
                        "each once")
    files = lock["files"]
    if not isinstance(files, dict) or not files:
        raise LockError(f"{path.name} `files` must map each vendored file to its sha256")
    root = vendor / "usage_weights"
    present = {p.relative_to(vendor).as_posix() for p in root.rglob("*")
               if p.is_file() and "__pycache__" not in p.parts} if root.is_dir() else set()
    if set(files) != present:
        missing, extra = sorted(set(files) - present), sorted(present - set(files))
        raise LockError(f"vendored usage_weights does not match {path.name}: "
                        f"missing {missing}, not in the lock {extra}")
    for name, digest in files.items():
        actual = hashlib.sha256((vendor / name).read_bytes()).hexdigest()
        if actual != digest:
            raise LockError(f"vendored {name} does not match its sha256 in {path.name}")
    for table in tables:
        if f"usage_weights/data/weights/{table}.json" not in files:
            raise LockError(f"{path.name} accepts table {table!r}, which is not vendored")
    return lock


#: Where the package's code is imported from: this repo's own `vendor/`, never `VENDOR`, which a test
#: may point at a temporary copy whose data it edits. Importing from a copy that is later deleted
#: would leave `usage_weights` pointing at files that are gone.
PACKAGE_PATH = ROOT / "vendor"


def _package():
    if str(PACKAGE_PATH) not in sys.path:
        sys.path.insert(0, str(PACKAGE_PATH))
    import usage_weights  # noqa: PLC0415 (vendored, path set above)
    return usage_weights


def _lock_path(path) -> str:
    return str(Path(path) if path is not None else DEFAULT_LOCK)


@functools.lru_cache(maxsize=None)
def _accepted_index(path: str, vendor: str) -> dict:
    """The vendored index (`data/index.json`, schema 1) held to the ids the lock
    accepts, in the package's own shape: the entries of every accepted table in
    order of `effective`. An accepted id the index does not list is refused; an
    indexed id the lock does not accept prices nothing here."""
    lock = read_lock(Path(path), Path(vendor))
    name = Path(path).name
    try:
        doc = json.loads((Path(vendor) / "usage_weights" / "data" / "index.json")
                         .read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise LockError("vendored usage_weights/data/index.json could not be read") from None
    try:
        _package().validate_index(doc, check_ids=False)
    except ValueError as error:
        raise LockError(f"vendored usage_weights/data/index.json is not sound: {error}") from None
    entries = [entry for entry in doc["tables"] if entry["id"] in lock["tables"]]
    missing = sorted(set(lock["tables"]) - {entry["id"] for entry in entries})
    if missing:
        raise LockError(f"{name} accepts {missing}, which the vendored index does not list")
    return {"schema": doc["schema"], "tables": entries}


def table_index(lock: Path | None = None) -> dict:
    """The accepted tables, as an index document (`{"schema": 1, "tables":
    [{"id", "effective", "usd_per_point"}, ...]}`), in order of `effective`."""
    return _accepted_index(_lock_path(lock), str(VENDOR))


def charged_table(instant, lock: Path | None = None, index: dict | None = None) -> str:
    """As charged: the id of the accepted table in force at `instant` (an aware
    datetime or an ISO 8601 string with its zone; the package's `table_for`),
    for work that happened then: a run's fire time. ValueError before the first
    table's `effective`. `index`, an index document, stands in for the accepted
    tables (the shared test vectors carry their own)."""
    return _package().table_for(instant, table_index(lock) if index is None else index)


def current_table(now=None, lock: Path | None = None) -> str:
    """Current: the id of the newest accepted table whose `effective` has passed at
    `now` (default: the clock), for a figure that looks forward or compares
    across weeks."""
    return charged_table(datetime.now(timezone.utc) if now is None else now, lock)


def rate_for(table_id: str, lock: Path | None = None) -> float:
    """Dollars per point the index sets for an accepted table, for a record with
    no token counts."""
    for entry in table_index(lock)["tables"]:
        if entry["id"] == table_id:
            return float(entry["usd_per_point"])
    raise LockError(f"table {table_id!r} is not an accepted table")


def newest_table(lock: Path | None = None) -> str:
    """The id of the last accepted table, whether or not its `effective` has
    passed: the one whose rate `evals/budget.yml` holds."""
    return table_index(lock)["tables"][-1]["id"]


def table_rate(rate: float, table_id: str, lock: Path | None = None) -> float:
    """The dollars per point that price a record with no token counts at
    `table_id`, given `rate`, the budget's `legacy_usd_per_point`: `rate`
    itself for the newest accepted table (`evals/budget.yml` holds its rate, and
    a test ties the two), the index's rate for an older one, so that a week
    priced at an older table keeps its figures when a later table sets a new
    rate. A table the lock does not accept leaves `rate` as it is."""
    try:
        return rate if table_id == newest_table(lock) else rate_for(table_id, lock)
    except LockError:
        return rate


def record_rate(rate: float, table_id: str, lock: Path | None = None) -> float:
    """The dollars per point for a stored record's dollars-only part, from the
    table that priced it (or was in force when it ran): the lower of `rate`, the
    budget's `legacy_usd_per_point`, and the index's rate for the table. The
    budget can raise a charge (a lower rate) but never lower one below the
    index, so accepting a table with a higher rate before its `effective` date
    cannot charge an earlier record fewer points. A table the lock does not
    accept leaves `rate` as it is."""
    try:
        return min(rate, rate_for(table_id, lock))
    except LockError:
        return rate


@functools.lru_cache(maxsize=None)
def _locked_table(path: str, vendor: str, table_id: str) -> dict:
    lock = read_lock(Path(path), Path(vendor))
    if table_id not in lock["tables"]:
        raise LockError(f"table {table_id!r} is not one {Path(path).name} accepts "
                        f"({lock['tables']})")
    return _package().load_table(
        Path(vendor) / "usage_weights" / "data" / "weights" / f"{table_id}.json")


def table(path: Path | None = None, table_id: str | None = None) -> dict:
    """The weight table `table_id` names (an accepted id), or the current one
    without it, loaded once per process."""
    return _locked_table(_lock_path(path), str(VENDOR),
                         table_id if table_id is not None else current_table(None, path))


def role_records(block) -> list[dict] | None:
    """The package records for one `usage.measured.<role>` block, or None
    when its token counts are not all known. A role that made no call has
    none."""
    if not isinstance(block, dict) or not block.get("calls"):
        return []
    models = block.get("models")
    if not isinstance(models, dict) or not models:
        return None
    records = []
    for model, counts in models.items():
        if not isinstance(counts, dict):
            return None
        tokens = {}
        for name, kind in TOKEN_NAMES:
            if not _number(counts.get(name)):
                return None
            tokens[kind] = int(counts[name])
        if not _number(counts.get(CACHE_TOTAL)):
            return None
        tokens["cache_write"] = int(counts[CACHE_TOTAL])
        records.append({"model": model, "tokens": tokens,
                        "usd": counts.get("cost_usd")})
    split = block.get("cache_creation")
    if len(records) == 1 and isinstance(split, dict) \
            and all(_number(split.get(name)) for name, _ in CACHE_SPLIT):
        tokens = records[0]["tokens"]
        parts = {kind: int(split[name]) for name, kind in CACHE_SPLIT}
        if sum(parts.values()) <= tokens["cache_write"]:
            tokens["cache_write"] -= sum(parts.values())
            tokens.update(parts)
    return records


def _zero() -> dict:
    return {meter: {"points": 0.0, "low": 0.0, "high": 0.0} for meter in METERS}


def estimate_blocks(blocks, legacy_usd_per_point=None, lock: Path | None = None,
                    scale=1, table_id: str | None = None) -> dict:
    """The allowance estimate of a list of `usage.measured` blocks (one per
    trial, each with its `agent`, `judge` and `guard` roles), as
    `usage.allowance_estimate`.

    `points`, `low` and `high` are the all-models meter; `fable` is the
    Fable meter. Roles with no token counts add their dollars at
    `legacy_usd_per_point` (a point estimate, no range of its own) and are
    counted in `legacy_roles` and `legacy_usd`, as is a model the table does
    not price; one with neither tokens nor dollars, or without a legacy rate,
    is counted in `unpriced_roles`, and then the estimate is a floor.

    `scale` (finite, above 0) multiplies every points figure, converting the
    table's Ultra points to the account's own plan week; `legacy_usd` is
    dollars and is not scaled.

    `table_id` names the accepted table that prices the blocks: the caller's
    choice of as charged (`charged_table`) or current (`current_table`, which
    is also what no `table_id` means). `legacy_usd_per_point` is the rate of the
    newest accepted table (`rate_for`); an older table prices its dollars at
    the index's rate for it."""
    if isinstance(scale, bool) or not _number(scale) or not math.isfinite(scale) \
            or scale <= 0:
        raise ValueError("scale must be a finite number above 0")
    weights = table(lock, table_id)
    package = _package()
    known = {m for meter in weights["meters"].values() for m in meter["models"]}
    rate = legacy_usd_per_point if _number(legacy_usd_per_point) \
        and legacy_usd_per_point > 0 else None
    if rate is not None:
        rate = table_rate(rate, weights["id"], lock)
    records, legacy_usd, legacy_roles, unpriced, priced = [], 0.0, 0, 0, 0

    def legacy(usd) -> None:
        nonlocal legacy_usd, legacy_roles, unpriced
        if _number(usd) and rate is not None:
            legacy_usd += float(usd)
            legacy_roles += 1
        else:
            unpriced += 1

    for measured in blocks:
        for role in ROLES:
            block = measured.get(role) if isinstance(measured, dict) else None
            found = role_records(block)
            if found is None:
                legacy(block.get("cost_usd") if isinstance(block, dict) else None)
                continue
            # A model the table does not price (an older or newer model) is
            # charged its own dollars at the legacy rate.
            for record in found:
                if package.records.resolve_model(record["model"], known) is None:
                    legacy(record["usd"])
                else:
                    records.append(record)
            priced += bool(found)
    totals = _zero()
    for meter in METERS:
        result = package.estimate(records, weights, meter=meter)
        totals[meter] = {"points": result.points * scale, "low": result.low * scale,
                         "high": result.high * scale}
    legacy = legacy_usd / rate * scale if legacy_roles else 0.0
    main = totals["all_models"]
    return {"table": weights["id"],
            "points": main["points"] + legacy,
            "low": main["low"] + legacy,
            "high": main["high"] + legacy,
            "fable": totals["fable"],
            "roles_from_tokens": priced,
            "legacy_roles": legacy_roles,
            "legacy_usd": legacy_usd,
            "unpriced_roles": unpriced,
            "complete": legacy_roles == 0 and unpriced == 0}


def entry_points(model: str, tokens: dict, lock: Path | None = None,
                 table_id: str | None = None) -> float | None:
    """The unscaled all-models points of one model's token counts (the
    package's names: input, output, cache_read, cache_write_5m,
    cache_write_1h, cache_write), at the table `table_id` names (the current
    one without it); None when the table has no weights for the model. The
    usage feed's `publisher.token_points` is the sum of this over a block's
    entries, so a reader on the same table can check its own sum against it."""
    weights = table(lock, table_id)
    package = _package()
    known = {m for meter in weights["meters"].values() for m in meter["models"]}
    if package.records.resolve_model(model, known) is None:
        return None
    return package.estimate([{"model": model, "tokens": tokens}], weights,
                            meter="all_models").points


#: Who read a whole-percent weekly-meter value, as `usage_weights.reading_bounds`
#: names them: the CLI's meter event (run_eval's snapshots) truncates, and the
#: usage endpoint the workstation's collector stores (spend/meter-history.csv) rounds.
CLI = "cli"
USAGE_ENDPOINT = "usage_endpoint"


def reading_range(percent, reader: str) -> tuple[float, float]:
    """[low, high) in points that the true meter value lies in, given a
    whole-percent reading from `reader` (`CLI` or `USAGE_ENDPOINT`). A run's
    snapshot stores a fraction (0.63): pass it times 100."""
    low, high = _package().reading_bounds(percent, reader)
    return float(low), float(high)


def delta_range(before, after, reader: str) -> tuple[float, float]:
    """(low, high) in points of how far the meter truly moved between two
    whole-percent readings from `reader`: the later reading's range less the
    earlier one's (the package's `delta_bounds`). A CLI delta of 0 is anything
    below a point either way, so a one-run delta under a point says nothing of
    the run's own use."""
    low, high = _package().delta_bounds(before, after, reader)
    return float(low), float(high)


def week_range(before, after, reader: str = CLI) -> tuple[float, float]:
    """(low, high) points the weekly meter truly moved over a run, from the
    seven_day window's `from` and `to` fractions (0.63 is a reading of 63) as
    `reader` saw them, with the low end held at zero (a week that did not reset
    never moves down). The one place the run readers turn those fractions into
    points."""
    low, high = delta_range(float(before) * 100, float(after) * 100, reader)
    return max(0.0, low), max(0.0, high)


def estimate_session(models, usd=None, legacy_usd_per_point=None,
                     lock: Path | None = None, scale=1, table_id: str | None = None) -> dict:
    """The allowance estimate of one session's calls (a scheduled-task fire
    in the fire ledger): `models` is its per-model token counts, in
    `usage.measured.<role>.models`' shape, and `usd` its dollars, which price
    it at `legacy_usd_per_point` when the token counts are missing. Same
    result as `estimate_blocks` (`scale` included); with neither, `unpriced_roles` is 1."""
    block = {"calls": 1, "models": models, "cost_usd": usd}
    return estimate_blocks([{"agent": block}], legacy_usd_per_point, lock, scale, table_id)
