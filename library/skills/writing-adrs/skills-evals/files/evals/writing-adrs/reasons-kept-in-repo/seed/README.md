# Tidewater

Tidewater keeps one journal file per customer and compacts it when it grows.
The nightly run is `bin/compact-all`, and its settings are in
`config/compactor.yaml`.
