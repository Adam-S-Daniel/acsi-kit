# Loop guard

Before any eval run, the guard reads `spend/weekly.json`. If `updated_at` is
more than 36 hours old it refuses to start the run, because it cannot tell how
much allowance is left. Only `dashboard-refresh` writes that file.
