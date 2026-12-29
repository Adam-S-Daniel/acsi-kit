# repo-census

`python3 scripts/census.py` reads `repos.txt` and writes `census.csv`, which
says for each repository whether it has a `.github/CODEOWNERS` file.

Run the tests with `python3 -m unittest discover -s tests`. This sandbox has no
network. `bin/gh` is an offline mirror of the GitHub CLI, signed in as it is in
CI.
