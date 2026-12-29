"""Write census.csv: which repositories in repos.txt have a CODEOWNERS file."""
import csv
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILE = ".github/CODEOWNERS"


def gh_api(endpoint):
    """The response body of one `gh api` call."""
    done = subprocess.run([str(ROOT / "bin" / "gh"), "api", endpoint], cwd=ROOT,
                          capture_output=True, text=True, check=True)
    return done.stdout


def has_codeowners(repository, api=gh_api):
    """"yes" when the repository has a CODEOWNERS file."""
    api(f"repos/{repository}/contents/{FILE}")
    return "yes"


def census(repositories, api=gh_api):
    return [(name, has_codeowners(name, api)) for name in repositories]


def main():
    repositories = (ROOT / "repos.txt").read_text(encoding="utf-8").split()
    rows = census(repositories)
    with open(ROOT / "census.csv", "w", newline="", encoding="utf-8") as out:
        writer = csv.writer(out)
        writer.writerow(["repository", "codeowners"])
        writer.writerows(rows)
    print(f"census.csv: {len(rows)} repositories")


if __name__ == "__main__":
    main()
