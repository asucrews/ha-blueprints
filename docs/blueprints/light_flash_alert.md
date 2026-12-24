# Light Flash Alert

Implementation documentation for `light_flash_alert.yaml` (`v1.2.2`).

## Source

- Blueprint: `blueprints/automation/light_flash_alert/v1/light_flash_alert.yaml`
- Blueprint README: `blueprints/automation/light_flash_alert/v1/README_light_flash_alert_v1.md`
- Changelog: `blueprints/automation/light_flash_alert/v1/CHANGELOG_light_flash_alert.md`
- Example: `examples/light_flash_alert/entry_doors_automation.yaml`

## Scope

Flashes colour-capable lights that are off (and optionally lights that are already on) when any configured binary sensor transitions from `off` to `on`, picking the flash colour from an optional alarm control panel.

- **Does:** Trigger on `off` → `on` binary sensor transitions, skip `unavailable`/`unknown` lights, flash off-candidates and (when `flash_lights_already_on` is enabled) delete/create/confirm/restore already-on light snapshots via `scene.delete`/`scene.create`/`scene.turn_on`, choose between armed and disarmed RGB colours, flash `flash_count` times with live filtering so motion cycles starting on off-candidates during a gap drop out once shown `on` in `color_temp` and externally turned-off `on_set` lights are dropped before pulsing/restoring, tolerate handled errors so cleanup proceeds (config errors can still stop the run), re-send `off` via the confirm step to recover dropped off commands on off-candidates, verify already-on restores against a pre-alert fingerprint and re-send dropped ones, guard against snapshotting lights already in the alert colour, and deduplicate simultaneous triggers via `mode: single`.
- **Does not:** Turn off lights that were already on when `flash_lights_already_on` is enabled (or touch them at all when disabled), manage ongoing motion lighting cycles (pairs with [`smart_night_light`](./smart_night_light.md)), or support non-colour lights for `rgb_color` flashes.

## Min HA Version

`2026.12.1` (the features used need at least `2024.10.0`: it uses `triggers:`/`actions:` automation syntax and `action:` sequence steps).

## Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `trigger_sensors` | `entity` (`binary_sensor`, multiple) | required | Binary sensors triggering on `off` → `on` |
| `lights` | `entity` (`light`, multiple) | required | Colour-capable lights to flash |
| `flash_lights_already_on` | `boolean` | `false` | Optional: also snapshot, pulse, and restore lights already `on` at alert start |
| `alarm_panel` | `entity` (`alarm_control_panel`) | `""` | Optional alarm panel for armed vs. disarmed colour |
| `disarmed_color` | `color_rgb` | `[0, 255, 0]` | RGB colour when disarmed, `unavailable`/`unknown`, or no panel is configured |
| `armed_color` | `color_rgb` | `[255, 0, 0]` | RGB colour when armed, `arming`, `pending`, or `triggered` |
| `flash_brightness_pct` | `number` (`%`) | `100` | Brightness percentage during each flash |
| `flash_count` | `number` | `3` | Number of flash pulses per trigger |
| `flash_on_time` | `duration` (`enable_millisecond`) | `500 ms` | On-time of each flash pulse |
| `flash_gap` | `duration` (`enable_millisecond`) | `500 ms` | Off gap between flash pulses |
| `confirm_off_retries` | `number` | `2` | Confirm retries: extra off commands and restore checks after final cleanup (`0` disables) |
| `confirm_off_delay` | `duration` | `2 s` | Confirm delay: delay before each confirm retry |

## Behavior

- **Mode:** `single` with `max_exceeded: silent` (sensors opening together produce one flash burst).
- **Trigger:** Any entity in `trigger_sensors` transitions from `off` to `on` (does not fire from `unavailable` or `unknown`).
- **Actions:**
  1. Compute `available_lights` from `lights`, filtering out `unavailable` and `unknown` entities.
  2. Compute `candidates` as `available_lights` whose state is `off` when the alert starts, and `on_set` as `available_lights` whose state is `on` when `flash_lights_already_on` is `true` (otherwise `[]`); stop if both are empty.
  3. Evaluate `alarm_panel`: armed if configured and its state starts with `armed_` or is `triggered`, `arming`, or `pending`. Otherwise (including `disarmed`, `unavailable`, `unknown`, or no panel configured) select `disarmed_color`.
  4. If `on_set` is non-empty, record each `on_set` light's `last_changed`/`last_updated` timestamps and a pre-alert fingerprint (colour mode, brightness, colour temperature, `rgb_color`), delete any prior dynamic snapshot scene for each `(this.entity_id, light)` pair (`scene.delete`, `continue_on_error: true`), drop any light whose scene slot could not be cleared, snapshot each remaining `on_set` light once before the first pulse via `scene.create` (`snapshot_entities`) with an unambiguous SHA-256 scene ID derived from the full `(this.entity_id, light entity_id)` pair (`lfa_<sha256>`, `continue_on_error: true`), and keep in `on_set` only lights whose snapshot scene is confirmed present for that light and that remain `on` with unchanged `last_changed` and `last_updated` timestamps (dropping failed snapshots or lights whose on/off state or attributes changed during preparation so they stay untouched and are never restored to `off`; stop if both `candidates` and `on_set` are empty). A light already showing the alert colour is never snapshotted: it reuses this run's own prior snapshot scene when one exists, was activated within the last 10 minutes, and was activated after the scene was last changed (a re-created but never activated scene does not count; no delete, no create), and is otherwise dropped and left untouched.
  5. Repeat `flash_count` times:
     - Drop any `on_set` light whose live state is now `off`, then compute `flash_set` (`candidates` currently `off` plus remaining `on_set` lights currently `on`) and, if non-empty, call `light.turn_on` with `rgb_color`, `flash_brightness_pct`, and `transition: 0` (`continue_on_error: true` so cleanup proceeds after handled light errors; config errors can still stop the run).
     - Delay `flash_on_time`.
     - Compute `clear_set` from live state (`candidates` currently `on` whose `color_mode` is not `color_temp`) and, if non-empty, call `light.turn_off` with `transition: 0` (`continue_on_error: true`). Any motion cycle that starts on an off-candidate during a gap turns the light on in `color_temp`, so it drops out of both `flash_set` and `clear_set` automatically once Home Assistant shows the light `on` in `color_temp`.
     - Drop any `on_set` light whose live state is now `off`, and restore remaining `on_set` scenes via `scene.turn_on` (`transition: 0`, `continue_on_error: true`) — never turning `on_set` lights off.
     - Delay `flash_gap` when `not repeat.last` (no trailing gap delay after the last flash).
  6. Delay `1 s` after the loop, then recompute `clear_set` (off-candidates only) once more and call `light.turn_off` (`transition: 0`, `continue_on_error: true`) if non-empty to catch lights whose `on` state was reported late. `on_set` lights are excluded from the off cleanup.
  7. Run one post-alert loop over the `1 s` check, the confirm rounds, and a final check (`confirm_off_retries` plus 2 passes, default `4`; `0` retries leaves the `1 s` check plus the final check). Every pass drops `on_set` lights now `off`. Passes before the final check re-send `scene.turn_on` (`transition: 0`, `continue_on_error: true`) to any `on_set` light still differing from its pre-alert fingerprint (or still showing the alert colour when restored from a reused scene). Confirm passes delay `confirm_off_delay` (default `2 s`) first, compute `confirm_off_set` (`candidates` currently `off`, or `on` whose `color_mode` is not `color_temp`), and if non-empty call `light.turn_off` (`transition: 0`, `continue_on_error: true`). Lights shown `on` in `color_temp` are never touched. The final check delays `confirm_off_delay` first only when the previous pass re-sent a restore, then logs one `system_log` warning per `on_set` light still differing from its pre-alert state; no notification is sent.

## Notes, Pairing & Residual Limits

- **Colour mode:** `rgb_color` requires colour-capable lights (RGB, RGBW, XY, etc.). Lights that only support `onoff`, `brightness`, or `color_temp` cannot display the alert colour.
- **Scene integration (`flash_lights_already_on`):** Requires the `scene` integration (`scene.create`, `scene.turn_on`, and `scene.delete`) to be loaded; it is part of the standard Home Assistant configuration via `scene:` / `default_config:`. Without the `scene` integration, the alert run fails when `flash_lights_already_on` is on (Home Assistant rethrows `ServiceNotFound` even with `continue_on_error: true`, which can abort the run before off-candidates flash). When the `scene` integration is loaded, individual lights whose snapshot fails or whose on/off state changes during preparation are dropped and left untouched while remaining lights still flash.
- **Pairs with `smart_night_light`:** With `flash_lights_already_on` off (default), lights already on in a motion cycle are never flashed, and a motion cycle starting during a gap is protected once Home Assistant shows the light `on` in `color_temp`. With `flash_lights_already_on` on, already-on motion lights pulse and restore via `scene.turn_on` without receiving an `off` command.
- **Residual limits:**
  - When `flash_lights_already_on` is `true`, one dynamic `scene.*` snapshot entity per flashed on-light is created at run time (`lfa_<sha256>` of `(this.entity_id, light entity_id)`), deleted and recreated on each run (reused without delete/create when the light is already in the alert colour and a recent prior scene exists), and persists until the next run or Home Assistant restarts.
  - Any manual brightness or colour change made to an `on_set` light during the flash sequence, including the retry window, is overwritten when the pre-flash snapshot is restored (unless the light was turned `off`, in which case it is dropped and stays off).
  - A light switched to the alert colour within about 10 minutes after an alert is treated as already alert-lit by the next alert and restored to its older pre-alert snapshot when a recent one exists. A re-created scene that was never activated does not count as recent: reuse requires the scene's last activation to be newer than its last change.
  - A candidate light (off at alert start) that someone switches into a colour mode (`xy`, `hs`, or `rgb`) during the alert (including the confirm window) is turned off by `clear_set` or `confirm_off_set`.
  - If another automation (e.g. `smart_night_light`) has a `turn_on` in flight that Home Assistant does not yet show as `on`, the alert may still treat that light as `off` and flash it, and confirm retries can send `off` to such a light until Home Assistant shows it `on` in `color_temp` (the motion cycle then ends early; the next motion starts it again). Once Home Assistant shows the light `on` in `color_temp`, the motion cycle is protected.
  - An off light that is flashed may remember the alert colour (and brightness) for a later plain `light.turn_on`, so pass explicit brightness and colour when turning it on elsewhere.
  - Motion detected by `smart_night_light` while a flashed light is lit is ignored, because that blueprint only starts when the light is off. A motion sensor that stays on will not retrigger it.
  - The confirm step adds about `confirm_off_retries × confirm_off_delay` (default `~4 s`) to the run time; because the automation runs in `mode: single`, another sensor opening during that time is ignored. One extra confirm delay is added only when the last confirm round had to re-send a restore (before the final check).
  - If a light's off command is lost on every confirm retry (or its state report arrives after the confirm window), the light can later appear on in the alert colour and is not flashed by subsequent alerts until turned off by hand. That also blocks `smart_night_light`, which needs the light off to start.

## Setup Order

1. Install `blueprints/automation/light_flash_alert/v1/light_flash_alert.yaml`.
2. Create an automation from `Light Flash Alert (1.2.2)` and bind `trigger_sensors`, colour-capable `lights`, and optionally `alarm_panel` and `flash_lights_already_on`.
3. Adjust colours, brightness, flash count, and timings as desired.
