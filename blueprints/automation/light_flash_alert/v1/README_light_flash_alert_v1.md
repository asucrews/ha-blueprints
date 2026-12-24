# Light Flash Alert v1

Flashes colour-capable lights that are off (and optionally lights that are already on) when any configured binary sensor transitions from `off` to `on`, picking the flash colour from an optional alarm control panel.

## Files

- `light_flash_alert.yaml` — automation blueprint (`v1.2.2`).
- `CHANGELOG_light_flash_alert.md` — version history.

## What the Blueprint Does

- **Trigger:** Fires when any sensor in `trigger_sensors` transitions strictly from `off` to `on` (ignoring `unavailable`/`unknown` transitions). Runs in `mode: single` with `max_exceeded: silent` so multiple sensors opening together produce one flash burst.
- **Actions:**
  1. Resolves `available_lights` from `lights` by skipping any entity whose state is `unavailable` or `unknown`.
  2. Splits `available_lights` into `candidates` (lights whose state is `off` when the alert starts) and, when `flash_lights_already_on` is `true`, `on_set` (lights whose state is `on` when the alert starts; empty when `flash_lights_already_on` is `false`). Stops immediately if both are empty.
  3. Checks the optional `alarm_panel`: if configured and its state starts with `armed_` or is `triggered`, `arming`, or `pending`, selects `armed_color` (default `[255, 0, 0]`); otherwise (including `disarmed`, `unavailable`, `unknown`, or no panel configured) selects `disarmed_color` (default `[0, 255, 0]`).
  4. When `on_set` is non-empty, records each `on_set` light's `last_changed`/`last_updated` timestamps and a pre-alert fingerprint (colour mode, brightness, colour temperature, `rgb_color`), deletes any prior dynamic snapshot scene for each `(this.entity_id, light)` pair (`scene.delete`, `continue_on_error: true`), drops any light whose scene slot could not be cleared, snapshots each remaining `on_set` light once before the first pulse via `scene.create` (`snapshot_entities`) using an unambiguous SHA-256 scene ID derived from the full `(this.entity_id, light entity_id)` pair (`lfa_<sha256>`), and keeps in `on_set` only lights whose snapshot scene is confirmed present for that light and that are still `on` with unchanged `last_changed` and `last_updated` timestamps (dropping any failed snapshot or light whose on/off state or attributes changed during preparation so it stays untouched and is never restored to `off`; stops if no eligible lights remain). A light already showing the alert colour is never snapshotted: it reuses this run's own prior snapshot scene when one exists, was activated within the last 10 minutes, and was activated after the scene was last changed (no delete, no create), and is otherwise dropped and left untouched. Per-entity scenes allow dropping an individual light if it is turned off mid-run without restoring it via `scene.turn_on`.
  5. Repeats `flash_count` times (default `3`):
     - Drops any light in `on_set` whose live state is now `off`, then computes `flash_set` (`candidates` whose live state is `off`, plus remaining `on_set` lights whose live state is `on`) and, if non-empty, calls `light.turn_on` with `rgb_color`, `flash_brightness_pct` (default `100%`), and `transition: 0` (`continue_on_error: true` so cleanup proceeds after handled light errors; config errors can still stop the run).
     - Delays `flash_on_time` (default `0.5 s`).
     - Recomputes `clear_set` (`candidates` whose live state is `on` and whose `color_mode` is not `color_temp`) and, if non-empty, calls `light.turn_off` with `transition: 0` (`continue_on_error: true`). Because a motion cycle that starts during a gap turns an off-candidate on in `color_temp`, it drops out of both `flash_set` and `clear_set` automatically once Home Assistant shows the light `on` in `color_temp`.
     - Drops any light in `on_set` whose live state is now `off`, and restores the remaining `on_set` scenes via `scene.turn_on` (`transition: 0`, `continue_on_error: true`) — never turning `on_set` lights off.
     - Delays `flash_gap` (default `0.5 s`), skipped on `repeat.last` so there is no trailing gap after the final flash.
  6. Waits `1 s` after the loop, then recomputes `clear_set` (off-candidates only) once more and calls `light.turn_off` (`transition: 0`, `continue_on_error: true`) if non-empty to catch lights whose `on` state was reported late. `on_set` lights are excluded.
  7. Runs one post-alert loop over the `1 s` check, the confirm rounds, and a final check (`confirm_off_retries` plus 2 passes, default `4`; `0` retries leaves the `1 s` check plus the final check). Every pass drops `on_set` lights now `off`. Passes before the final check re-send `scene.turn_on` (`transition: 0`, `continue_on_error: true`) to any `on_set` light still differing from its pre-alert state (or still showing the alert colour when restored from a reused scene). Confirm passes delay `confirm_off_delay` (default `2 s`) first, recompute `confirm_off_set` (`candidates` currently `off`, or `on` with `color_mode != 'color_temp'`), and if non-empty call `light.turn_off` (`transition: 0`, `continue_on_error: true`). Lights shown `on` in `color_temp` are never touched. The final check delays `confirm_off_delay` first only when the previous pass re-sent a restore, then logs one `system_log` warning per `on_set` light still differing from its pre-alert state; no notification is sent.

## Notes, Compatibility & Residual Limits

- **Colour mode:** `rgb_color` requires colour-capable lights (such as RGB, RGBW, or XY). Colour-temperature-only or dimmable-only lights cannot display the alert colour.
- **Scene integration (`flash_lights_already_on`):** Requires the `scene` integration (`scene.create`, `scene.turn_on`, and `scene.delete`) to be loaded; it is included in standard Home Assistant configurations via `default_config:` or `scene:`. Without the `scene` integration, the alert run fails when `flash_lights_already_on` is on (Home Assistant rethrows `ServiceNotFound` even with `continue_on_error: true`, which can abort the run before off-candidates flash). When the `scene` integration is loaded, individual lights whose snapshot fails or whose on/off state changes during preparation are dropped and left untouched while remaining lights still flash.
- **Pairs with `smart_night_light`:** With `flash_lights_already_on` off (default), lights already on in a motion cycle are excluded at the start, and any motion cycle that starts during a gap is protected once Home Assistant shows the light `on` in `color_temp`. With `flash_lights_already_on` on, already-on motion lights pulse and restore via `scene.turn_on` without receiving an `off` command.
- **Residual limits:**
  - When `flash_lights_already_on` is `true`, one dynamic `scene.*` snapshot entity per flashed on-light is created at run time (`lfa_<sha256>` of `(this.entity_id, light entity_id)`), deleted and recreated on each run, and persists until the next run or Home Assistant restart.
  - Any manual brightness or colour adjustment made to an `on_set` light during the flash sequence, including the retry window, is overwritten by the pre-flash snapshot restore (unless the light is turned `off`, in which case it is dropped and stays off).
  - A candidate light (off when the alert starts) that someone switches into a colour mode (`xy`, `hs`, or `rgb`) during the alert (including the confirm-off window) is turned off by `clear_set` or `confirm_off_set`.
  - If another automation (e.g. `smart_night_light`) has a `turn_on` in flight that Home Assistant does not yet show as `on`, the alert may still treat that light as `off` and flash it, and confirm-off retries can send `off` to such a light until Home Assistant shows it `on` in `color_temp` (the motion cycle then ends early; the next motion starts it again). Once Home Assistant shows the light `on` in `color_temp`, the motion cycle is protected.
  - An off light that is flashed may remember the alert colour (and brightness) for a later plain `light.turn_on`, so pass explicit brightness/colour when turning it on elsewhere.
  - Motion detected by `smart_night_light` while a flashed light is lit is ignored, because that blueprint only starts when the light is off. A motion sensor that stays on will not retrigger it.
  - The confirm step adds about `confirm_off_retries × confirm_off_delay` (display names "Confirm retries" / "Confirm delay", default `~4 s`) to the run time; while the automation is still running (`mode: single`), another sensor opening is ignored. One extra confirm delay is added only when the last confirm round had to re-send a restore (before the final check).
  - A light switched to the alert colour within about 10 minutes after an alert is treated as already alert-lit by the next alert and restored to its older pre-alert snapshot when a recent one exists (a re-created scene that was never activated does not count as recent).
  - If a light's off command is lost on every confirm-off retry (or a state report arrives after the confirm-off window), the light can later show up on in the alert colour and is not flashed by subsequent alerts until turned off by hand. That also blocks `smart_night_light`, which needs the light off to start.
- **Minimum HA version:** `2026.12.1`.

## Key Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `trigger_sensors` | `binary_sensor` (multiple) | — | Binary sensors that trigger on `off` → `on` |
| `lights` | `light` (multiple) | — | Colour-capable lights to flash |
| `flash_lights_already_on` | `boolean` | `false` | Also snapshot, flash, and restore lights already `on` at alert start |
| `alarm_panel` | `alarm_control_panel` | `""` | Optional alarm panel for armed vs. disarmed colour |
| `disarmed_color` | `color_rgb` | `[0, 255, 0]` | RGB colour when disarmed, `unavailable`/`unknown`, or no panel set |
| `armed_color` | `color_rgb` | `[255, 0, 0]` | RGB colour when armed/arming/pending/triggered |
| `flash_brightness_pct` | `number` (`%`) | `100` | Brightness percentage during flashes |
| `flash_count` | `number` | `3` | Number of flash pulses per trigger |
| `flash_on_time` | `duration` | `500 ms` | Duration of each flash pulse |
| `flash_gap` | `duration` | `500 ms` | Off gap between flashes |
| `confirm_off_retries` | `number` | `2` | Confirm retries: extra off commands and restore checks after final cleanup (`0` disables) |
| `confirm_off_delay` | `duration` | `2 s` | Confirm delay: delay before each confirm retry |

## Setup

1. Create an automation from `Light Flash Alert (1.2.2)` in the Home Assistant UI (or YAML).
2. Bind `trigger_sensors` and colour-capable `lights`, and optionally select `alarm_panel`.
3. Adjust colours, brightness, flash count, or timing if needed.
