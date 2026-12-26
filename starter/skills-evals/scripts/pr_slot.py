#!/usr/bin/env python3
"""Whether an open bot pull request still holds its workflow's one slot (#1503).

`routine-fixture-supply.yml` and `eval-scope.yml` keep one pull request open at
a time, under a branch prefix. One that conflicts with its base stays open for
good, since auto-merge never lands it, and would block every later run. Both
jobs derive their change from `main`, so such a pull request can be closed and
made again.

Prints one line for the workflow:

    free            no open pull request has the prefix
    hold            at least one is not certainly stale: stand down
    stale 12 13     all of them are the roster App's own and conflict: close
                    them and go on

Only `mergeable_state: dirty` is stale. GitHub works the state out lazily, so
`unknown` is read again a few times and then keeps the slot. Reads go through
`gh api` with the caller's `GH_TOKEN`; nothing is written here.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from collections.abc import Callable

ROSTER_LOGIN = "example-adopter-skills-evals-roster[bot]"
UNKNOWN_TRIES = 4
UNKNOWN_WAIT_SECONDS = 5.0


def gh_api(path: str) -> object:
    done = subprocess.run(["gh", "api", path], check=True, capture_output=True, text=True)
    return json.loads(done.stdout)


def is_stale(pull: dict, repo: str) -> bool:
    head = pull.get("head") or {}
    return (pull.get("mergeable_state") == "dirty"
            and (pull.get("user") or {}).get("login") == ROSTER_LOGIN
            and (head.get("repo") or {}).get("full_name") == repo)


def slot(repo: str, base: str, prefix: str,
         fetch: Callable[[str], object] = gh_api,
         sleep: Callable[[float], None] = time.sleep) -> str:
    listed = fetch(f"repos/{repo}/pulls?state=open&base={base}&per_page=100")
    numbers = [int(pull["number"]) for pull in listed
               if pull["head"]["ref"].startswith(prefix)]
    if not numbers:
        return "free"
    for number in numbers:
        for attempt in range(UNKNOWN_TRIES):
            pull = fetch(f"repos/{repo}/pulls/{number}")
            if pull.get("mergeable_state") not in (None, "unknown"):
                break
            if attempt + 1 < UNKNOWN_TRIES:
                sleep(UNKNOWN_WAIT_SECONDS)
        if not is_stale(pull, repo):
            return "hold"
    return "stale " + " ".join(str(number) for number in numbers)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", required=True)
    parser.add_argument("--base", required=True)
    parser.add_argument("--prefix", required=True)
    args = parser.parse_args(argv)
    try:
        print(slot(args.repo, args.base, args.prefix))
    except (subprocess.CalledProcessError, OSError, ValueError, KeyError, TypeError) as error:
        print(f"pr_slot: could not read the pull requests ({type(error).__name__})",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
