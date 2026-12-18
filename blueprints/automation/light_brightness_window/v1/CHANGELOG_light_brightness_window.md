# CHANGELOG — Light Brightness Window

## v1.2.0 — 2026-12-17 — Verify and retry writes (#87)

- **Verify and retry (#87):** On-level `number.set_value` writes and `light.turn_on` brightness writes are now recorded and checked at the end of the run. Only entities that did not take the write (state unchanged since the send and still off target) are re-sent, up to 4 sends per entity, 60 s apart. A failed device write (for example a Zigbee "device did not respond") left the entity at its old value and nothing retried it; the retry is the only change for a working setup. Why: bursts of simultaneous writes at a window boundary could drop some of them silently.
- The retry never turns a light on and drops an entry instead of re-sending when the override or a blocker is on, the room is occupied (for deferred writes), the window side or target level changed, the light turned off, or someone changed the entity after the send. Entities that were unavailable at the first pass are not verified. Snapshot restores (`scene.turn_on`) are not verified because the snapshot level cannot be read back.
- If an entity is still off target after the last send, one `warning` is written to the system log (logger `blueprints.light_brightness_window`) naming the automation, the entity, its current value and the target. No notification and no new input.
- **New input `boundaries_only` (default off):** when on, lights change only at window start (to window brightness) and window end (to normal brightness). No snapshots are taken, and a light turning on, a restart or reload, an override or blocker release or a helper change never changes a light; on-level entities are still synced. `outside_fix` is ignored. Existing instances are unchanged.
- Added `tests/light_brightness_window_runtime.py` (parity with 1.1.1 for successful writes, retry paths, `boundaries_only`).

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
