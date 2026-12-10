# revenue-pipeline

Builds the weekly revenue report the finance channel reads every Monday.

    python3 -m pipeline.report data/events.csv

`data/events.csv` is the payment provider's export. The provider re-sends an
event when its webhook times out, so the same `id` can appear twice; each
event must count once. A refunded event counts as zero revenue.

Stages: `pipeline/ingest.py` reads the export, `pipeline/aggregate.py` sums
revenue per day, `pipeline/report.py` prints the report.
