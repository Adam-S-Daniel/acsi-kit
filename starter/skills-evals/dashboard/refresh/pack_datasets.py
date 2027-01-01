#!/usr/bin/env python3
"""Compress the big datasets in a build folder, in place, before they are compared and uploaded.

usage: pack_datasets.py <datasets folder>

Each dataset in PACKED becomes {"gz": "<base64 of the gzipped JSON>"}; the page's loader
(explorer/src/private/loaders.js, PACKED there) unpacks it and still reads a plain file. Every
upload stays in the artifact's file store for good, and the explorer document alone was 13 MB a day
(skills-evals#1617); packed it is about 1 MB. Running it twice changes nothing.
"""
import base64
import gzip
import json
import sys
from pathlib import Path

#: Must match PACKED in explorer/src/private/loaders.js: the page cannot unpack any other dataset.
PACKED = ("explorer", "run_stream", "threads", "usage_rows")


def pack(text: bytes) -> bytes:
    doc = json.loads(text)
    if isinstance(doc, dict) and set(doc) == {"gz"}:
        return text
    small = json.dumps(doc, separators=(",", ":"), ensure_ascii=False).encode()
    # mtime 0: the same data always gives the same file, so an unchanged dataset is not uploaded again.
    return json.dumps({"gz": base64.b64encode(gzip.compress(small, 9, mtime=0)).decode()}).encode()


def main(argv: list[str]) -> None:
    if len(argv) != 1:
        sys.exit(__doc__)
    for name in PACKED:
        path = Path(argv[0]) / f"{name}.json"
        if not path.is_file():
            sys.exit(f"STOP: {path} is missing, so it cannot be packed; run the build again.")
        before = path.read_bytes()
        after = pack(before)
        path.write_bytes(after)
        print(f"packed {name}: {len(before)} -> {len(after)} bytes")


if __name__ == "__main__":
    main(sys.argv[1:])
