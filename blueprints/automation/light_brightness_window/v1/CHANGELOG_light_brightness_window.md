# CHANGELOG — Light Brightness Window

## v1.1.1 — 2026-12-10 — Minimum Home Assistant 2026.12.1 (#56)

- Minimum Home Assistant version raised to 2026.12.1 (`min_version`). No behaviour change.

## v1.1.0

- **Reload recovery (#17):** Added an `automation_reloaded` trigger reusing `id: ha_start`, so reloading automations re-runs the same re-check as Home Assistant startup (recovering when a reload resets the `empty_for` timer or cancels a running `fix_delay`).
- **Docs & standards (#17):** Added a comment next to `mode: queued` (`max: 20`) and a description line explaining why concurrent runs are queued rather than dropped, and updated the description, README, and docs page for `1.1.0`.

## v1.0.0

Initial release.

- Daily brightness window automation (`mode: queued`, `max: 20`, `max_exceeded: silent`, `min_version: 2024.11.0`) for a selected list of dimmable `light` entities; never turns on a light that is off.
- Supports static fallback times/brightnesses or optional `input_datetime` / `input_number` helpers (sharing one source of truth with WITB+ Actions `night_profile` helpers), midnight-crossing windows (`start > end`), and safe no-op handling when `start == end` or a configured time helper is `unknown`/`unavailable`.
- Per-light temporary snapshot scenes (`scene.create` / `scene.turn_on` / `scene.delete`) at window start and end so pre-window states are restored only for lights that are still `on`, falling back to `normal_brightness_pct` when no snapshot exists (for example, lights turned on mid-window or after a restart).
- Immediate window brightness on `off -> on` during the window, tolerance-based duplicate-command skipping (`tolerance_pct`, default `2%`), and configurable outside-window turn-on correction (`outside_fix`: `any`, `stuck`, or `"off"` with `fix_delay`).
- Optional `on_level_entities` (`number`) synchronization scaled to `[1, hi]` (`hi = max - 1` when `max >= 255`, else `max`) so `0` and `255` "previous level" sentinels are never written, skipping unavailable or already-at-target entities.
- Layered controls: `automation_override` (full pause + reconcile when off), `blocking_entities` (`input_boolean` / `binary_sensor` pausing light commands only while preserving snapshots and on-level writes), `respect_others` (preserving custom levels with `context.parent_id`), and optional `occupancy_entity` boundary deferral and `empty_for` reapply/restore.
