# CHANGELOG — Curtains & Blinds

## v1.0.0

Initial release.

- Added `Curtains & Blinds (1.0.0)` (`min_version: 2024.10.0`) following `STANDARDS.md` and `NAMING.md`.
- **Morning open schedule:** Separate `weekday_open_time` and `weekend_open_time` time triggers gated natively on `workday_sensor` (`"on"` / `"off"`, failing closed on unavailable, unknown, or missing states) plus optional `open_conditions` (evaluated only when opening).
- **Evening close schedule:** Single `numeric_state` trigger on `sun.sun` `elevation` crossing below `close_sun_elevation` (default `-0.833°`) while `sun.sun` `rising` is `false`.
- **Independent cover & blind control:** Commands position-based `curtains` (`cover.open_cover` / `cover.close_cover`) and optional tilt-only `blinds` (`cover.set_cover_tilt_position` using `blind_open_tilt` default `50` and `blind_close_tilt` default `100`) independently.
- **Per-group retries with early stop:** Sends once, then waits up to `retry_interval` (default `00:07:30`) via `wait_for_trigger` and retries only groups still not in the target state up to `retry_count` times (default `3`), stopping early as soon as all healthy groups leave `"closed"` (open) or `"open"` (close), or if gating activates.
- **Close-only recovery & native safety:** Reconciles open covers on `homeassistant` `start`, `automation_reloaded`, `override_off`, `blocker_off`, and manual UI runs only when `sun.sun` `elevation < close_sun_elevation` and `rising` is `false` (never opens on recovery). Uses native `condition: state` (`match: any`) for all input cover and control checks so entity registry UUIDs work cleanly and unavailable, unknown, or missing cover groups are skipped without acting.
- **Controls & Gating:** Supports `automation_override`, `blocking_entities`, `extra_conditions`, and `open_conditions`.
