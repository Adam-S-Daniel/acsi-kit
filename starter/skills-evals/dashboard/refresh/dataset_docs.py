#!/usr/bin/env python3
"""Write the live `datasets/<id>` update for every file dataset, one JSON file each.

usage: dataset_docs.py --out <folder> --at <ISO time> '<json {dataset id: "/_blob/<id>"}>' [--without <dataset id>]

--without leaves out a dataset the live dashboard does not have.

The argument names the files uploaded this run; a dataset not in it keeps its live
`source` and is only stamped. Each file also carries FIELDS from page/datasets.json,
so the live dashboard's labels and freshness limits follow the repository. Until
2026-12-23 the refresh wrote `source` and `updated` alone: limits set in October,
when refreshes ran every 2 hours, still marked panels out of date on a daily one.
"""
import datetime
import json
import re
import sys
from pathlib import Path

DATASETS = Path(__file__).resolve().parents[1] / "page" / "datasets.json"
FIELDS = ("title", "description", "schedule", "staleAfterHours")
BLOB = re.compile(r"/_blob/[A-Za-z0-9_-]+")


def docs(defined: dict[str, dict], uploads: dict[str, str], at: str) -> dict[str, dict]:
    files = {k: v for k, v in defined.items() if (v.get("source") or {}).get("kind") == "file"}
    unknown = sorted(set(uploads) - set(files))
    if unknown:
        sys.exit(f"STOP: page/datasets.json defines no file dataset named {', '.join(unknown)}.")
    bad = sorted(k for k, url in uploads.items() if not isinstance(url, str) or not BLOB.fullmatch(url))
    if bad:
        sys.exit(f"STOP: not a /_blob/ url: {', '.join(bad)}. Pass the `url` upload_asset returned.")
    out = {}
    for name, spec in files.items():
        out[name] = {k: spec[k] for k in FIELDS if k in spec}
        out[name]["updated"] = {"at": at, "by": "Claude"}
        if name in uploads:
            out[name]["source"] = {"kind": "file", "name": name + ".json", "url": uploads[name]}
    return out


def main(argv: list[str]) -> None:
    without = argv.pop() if len(argv) == 7 and argv[5] == "--without" else None
    if without:
        argv.pop()
    if len(argv) != 5 or argv[0] != "--out" or argv[2] != "--at":
        sys.exit(__doc__)
    if datetime.datetime.fromisoformat(argv[3].replace("Z", "+00:00")).tzinfo is None:
        sys.exit("--at needs a time zone")
    with DATASETS.open() as f:
        defined = json.load(f)
    if without and defined.pop(without, None) is None:
        sys.exit(f"STOP: page/datasets.json defines no dataset named {without}.")
    folder = Path(argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    written = docs(defined, json.loads(argv[4]), argv[3])
    for name, doc in written.items():
        (folder / f"{name}.json").write_text(json.dumps(doc, indent=1))
    print(f"wrote {len(written)} dataset updates: {' '.join(written)}")


if __name__ == "__main__":
    main(sys.argv[1:])
