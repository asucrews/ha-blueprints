# CHANGELOG — Restart Hook Test

## v1.0.0

Initial release.

- Script blueprint (`mode: parallel`, `max_exceeded: silent`) that logs the hook variables (`reason`, `clean`, `previous_version`, each `n/a` when absent), sleeps `delay_seconds` (0–60, default `0`), and confirms with `{"ok": succeed}` (`succeed` default `true`).
