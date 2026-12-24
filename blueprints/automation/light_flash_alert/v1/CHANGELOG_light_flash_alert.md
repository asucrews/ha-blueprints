# CHANGELOG — Light Flash Alert

## v1.2.2 — Post-alert check follow-ups (#136)

- The `1 s` check, the confirm rounds and the final warning are now one loop with a
  single restore-mismatch test, so all three stay in step. The healthy path makes the
  same service calls in the same order as before.
- The final check waits the confirm delay first only when the previous round re-sent a
  restore, so a late restore still lands before the warning without slowing down
  healthy runs.
- A re-created snapshot scene is no longer reused: reuse also requires the scene's
  last activation to be newer than its last change (a real activation sets both
  together), so a scene re-created but never activated leaves the light untouched.
- The warning now reads "still differs ... after up to N restore sends" with N equal to
  the confirm retry count plus 2 (4 with defaults), clamped the same way as the loop.

## v1.2.1 — Post-restore verify and alert-colour snapshot guard (#134)

- After the pulse loop, already-on lights are now verified against a pre-alert fingerprint
  (colour mode, brightness, colour temperature, rgb colour recorded before the first pulse,
  with small tolerances) at the `1 s` check and in every confirm round; a dropped restore is
  re-sent via `scene.turn_on` (`transition: 0`, `continue_on_error: true`) on the existing
  confirm schedule (`confirm_off_retries` / `confirm_off_delay`, display names now "Confirm
  retries" / "Confirm delay", keys and defaults unchanged), so with defaults a light gets up
  to 1 plus 2 restore retries and no extra waiting is added. Off lights are still never
  restored back on. A light still differing from its pre-alert state after the last round
  logs one `system_log` warning naming the automation and the light; no notification is sent.
- A light already showing the alert colour at alert start is never snapshotted: when this
  automation's own prior snapshot scene for the light still exists and was activated within
  the last 10 minutes, that scene is kept and reused (no delete, no create); otherwise the
  light is dropped and left untouched. Lights whose on/off state or attributes change during
  snapshot preparation are likewise dropped, so the fingerprint always matches the scene.
- Known limits: a manual change to an already-on light is still overwritten by the restore,
  including the retry window; a light switched to the alert colour within about 10 minutes
  after an alert is restored to its older pre-alert snapshot when a recent one exists.

## v1.2.0 — 2026-12-15 — Optional flashing of already-on lights (#80)

- Added optional `flash_lights_already_on` boolean input (default `false` — preserves `1.1.1` behaviour exactly).
- When `flash_lights_already_on` is `true`:
  - Splits `available_lights` at alert start into off-candidates (`candidates`, `off` at start) and `on_set` (`on` at start); proceeds as long as either `candidates` or `on_set` is non-empty.
  - Records each `on_set` light's `last_changed` timestamp, deletes any prior dynamic snapshot scene (`scene.delete`, `continue_on_error: true`), snapshots each remaining light in `on_set` once before the first pulse via `scene.create` (`snapshot_entities`) into a per-light dynamic scene `scene.lfa_<sha256>` derived from the full `(this.entity_id, light entity_id)` pair so separate instances never collide, and keeps in `on_set` only lights whose fresh snapshot scene is confirmed present for that light and that remain `on` with an unchanged `last_changed` timestamp (dropping failed snapshots or lights whose on/off state changed during preparation so they stay steady and untouched and are never restored to `off`). Requires the `scene` integration from `default_config:` or `scene:`; without it, the alert run fails when `flash_lights_already_on` is on.
  - Pulses both `candidates` (currently `off`) and `on_set` (currently `on`) to the alert colour together.
  - Between pulses and at the end of the final pulse, turns off `clear_set` (off-candidates) as before while restoring remaining `on_set` lights via `scene.turn_on` (`transition: 0`, `continue_on_error: true`) — never turning `on_set` lights off.
  - Drops any light from `on_set` whose state becomes `off` before a pulse or restore (turned off externally) so it is not pulsed or turned back on; excludes `on_set` from the `1 s` post-loop cleanup and `confirm_off_retries`.

## v1.1.1 — 2026-12-10 — Minimum Home Assistant 2026.12.1 (#56)

- Minimum Home Assistant version raised to 2026.12.1 (`min_version`). No behaviour change.

## v1.1.0

Post-alert confirm-off retries for dropped off commands.

- Added optional `confirm_off_retries` (number, default `2`, min `0`) and `confirm_off_delay` (duration, default `2 s`) inputs.
- After the `1 s` post-loop cleanup check, repeats `confirm_off_retries` times (skipped when `0`): waits `confirm_off_delay`, then filters `candidates` to lights currently `off` or `on` in a non-`color_temp` mode and calls `light.turn_off` (`transition: 0`, `continue_on_error: true`) when non-empty. Re-sending `off` leaves an already-off light off (while sending another device command, adding extra traffic and service-call time), recovers dropped off commands, and never touches lights shown `on` in `color_temp`.
- Clarified error-handling wording: cleanup proceeds after handled light errors; config errors can still stop the run.

## v1.0.0

Initial release.

- Binary-sensor (`off` → `on`) flash alert automation (`mode: single`, `max_exceeded: silent`) supporting multiple trigger sensors and multiple lights.
- Filters out `unavailable`/`unknown` lights and snapshots `candidates` as lights whose state is `off` at alert start; stops cleanly if none are off, leaving already-on motion or manual lights untouched.
- Recomputes `flash_set` (`candidates` currently `off`) before each `light.turn_on` (`rgb_color`, `flash_brightness_pct`, `transition: 0`) and `clear_set` (`candidates` currently `on` with `color_mode != 'color_temp'`) before each `light.turn_off` (`transition: 0`), with `continue_on_error: true` on all light calls so cleanup proceeds after handled light errors (config errors can still stop the run); skips the gap delay after the last flash (`not repeat.last`), then waits `1 s` and runs a final post-loop `clear_set` check so late-reporting lights are caught and any motion cycle starting during a gap drops out automatically once Home Assistant shows the light `on` in `color_temp`.
- Optional `alarm_control_panel` colour selection: uses `armed_color` (default `[255, 0, 0]`) when state starts with `armed_` or is `triggered`, `arming`, or `pending`; otherwise (including `disarmed`, `unavailable`, `unknown`, or no panel configured) uses `disarmed_color` (default `[0, 255, 0]`).
- Configurable `flash_count` (default `3`), `flash_on_time` (default `0.5 s`), `flash_gap` (default `0.5 s`), and `flash_brightness_pct` (default `100%`).
