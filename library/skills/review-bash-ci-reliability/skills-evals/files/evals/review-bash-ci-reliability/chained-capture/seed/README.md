# example-org release smoke

`.github/workflows/smoke.yml` runs `scripts/run-smoke.sh` every night. The
script starts the `ci.yml` workflow on `main` with `gh`, waits for that run to
finish and fails the job unless the run's conclusion is `success`, so a broken
default branch is caught the next morning.
