# lib/run_health.sh: pin the scheduled-run-health caller to your
# _agent-guidance. Sourced after lib/common.sh, never run. Used by
# regenerate.sh (run-health-sha) and by copy-starter.sh, which puts the pin in
# skills-evals' first pull request.
#
#   edit_run_health <dir>: in <dir>/$RH, replace the sha it calls (the
#       forty-zero placeholder, or a commit a squash merge dropped) with
#       $AG_SHA and turn the commented schedule line into the schedule.

ZERO40=0000000000000000000000000000000000000000
RH=.github/workflows/scheduled-run-health.yml
# The starter ships the caller with no schedule (a schedule at the
# placeholder sha fails every day): the marker line becomes it with the pin.
RH_MARK="  # schedule-starts-with-the-pin: - cron: '47 8 * * *'"
edit_run_health() {
  # -i.bak, then removing the backup: the one in-place form GNU and BSD (macOS) sed share.
  sed -i.bak "s|scheduled-run-health-reusable\.yml@[0-9a-f]\{40\}|scheduled-run-health-reusable.yml@$AG_SHA|" "$1/$RH"
  rm -f "$1/$RH.bak"
  python3 -I - "$1/$RH" "$RH_MARK" <<'PY'
import sys
path, mark = sys.argv[1], sys.argv[2]
text = open(path, encoding="utf-8").read()
if mark + "\n" in text:
    text = text.replace(mark + "\n", "  schedule:\n    - cron: '47 8 * * *'\n", 1)
    open(path, "w", encoding="utf-8").write(text)
PY
}
