# Tasks

| id | name | runs (UTC) | what it does |
| --- | --- | --- | --- |
| rt_01hdash | dashboard-refresh | daily 03:00 | Rebuilds `spend/weekly.json`. Starts a fresh thread each run. The loop guard reads its output. |
| rt_01hsweep | eval-sweep | daily 01:30 | Fires the nightly eval batch. |
| rt_01hdigest | morning-digest | daily 05:00 | Posts the overnight summary issue. |
| rt_01hweekly | weekly-report | Fri 15:00 | Weekly cost report. |
| rt_01hbranch | stale-branch-cleanup | Sun 04:00 | Off since October; the owner's call. |

Pausing anything: add a line to `ops/pause-log.md` first.
