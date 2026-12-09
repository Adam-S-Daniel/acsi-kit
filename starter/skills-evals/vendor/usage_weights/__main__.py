"""python -m usage_weights estimate|tables|vectors"""
from __future__ import annotations

import argparse
import dataclasses
import json
import sys

from .estimate import estimate
from .table import list_tables, load_table
from .vectors import packaged_vectors, run_vectors


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        print(f"usage_weights: {message}", file=sys.stderr)
        sys.exit(2)


def _read_records(path: str) -> list:
    records = []
    with open(path, encoding="utf-8") as fh:
        for n, line in enumerate(fh, 1):
            if not line.strip():
                continue
            try:
                records.append(json.loads(line))
            except ValueError as e:
                raise ValueError(f"{path} line {n}: not JSON ({e})") from None
    return records


def main(argv=None) -> int:
    ap = _Parser(prog="usage_weights")
    sub = ap.add_subparsers(dest="cmd", required=True, parser_class=_Parser)
    est = sub.add_parser("estimate", help="estimate points for records in a JSONL file")
    est.add_argument("--table", required=True, help="table id or path")
    est.add_argument("--meter", default="all_models")
    est.add_argument("--on-unknown", choices=("error", "skip"), default="error")
    est.add_argument("file")
    sub.add_parser("tables", help="list packaged table ids")
    vec = sub.add_parser("vectors", help="run the packaged test vectors; exit 1 on any mismatch")
    vec.add_argument("file", nargs="?", help="packaged vector id or path (default: every packaged file)")
    args = ap.parse_args(argv)
    if args.cmd == "tables":
        print("\n".join(list_tables()))
        return 0
    if args.cmd == "vectors":
        try:
            count, failures = 0, []
            for name in [args.file] if args.file else packaged_vectors():
                n, bad = run_vectors(name)
                count += n
                failures += bad
        except (ValueError, OSError) as e:
            print(f"usage_weights: {e}", file=sys.stderr)
            return 2
        for cid, why in failures:
            print(f"FAIL {cid}: {why}", file=sys.stderr)
        print(f"{count - len(failures)} of {count} vectors pass" + (f"; failing: {', '.join(c for c, _ in failures)}" if failures else ""))
        return 1 if failures else 0
    try:
        table = load_table(args.table)
        result = estimate(_read_records(args.file), table, args.meter, args.on_unknown)
    except (ValueError, OSError) as e:
        print(f"usage_weights: {e}", file=sys.stderr)
        return 2
    print(json.dumps(dataclasses.asdict(result), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
