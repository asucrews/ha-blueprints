# Light Flash Alert

Implementation documentation for `light_flash_alert.yaml` (`v1.1.1`).

## Source

- Blueprint: `blueprints/automation/light_flash_alert/v1/light_flash_alert.yaml`
- Blueprint README: `blueprints/automation/light_flash_alert/v1/README_light_flash_alert_v1.md`
- Changelog: `blueprints/automation/light_flash_alert/v1/CHANGELOG_light_flash_alert.md`
- Example: `examples/light_flash_alert/entry_doors_automation.yaml`

## Scope

Flashes colour-capable lights that are off when any configured binary sensor transitions from `off` to `on`, picking the flash colour from an optional alarm control panel while leaving already-on lights untouched.

- **Does:** Trigger on `off` → `on` binary sensor transitions, skip `unavailable`/`unknown` and already-on lights at alert start, choose between armed and disarmed RGB colours, flash `flash_count` times with live `flash_set`/`clear_set` filtering so motion cycles starting during a gap drop out once Home Assistant shows the light `on` in `color_temp`, tolerate handled light errors so cleanup proceeds (config errors can still stop the run), re-send `off` via `confirm_off_retries` to recover dropped off commands, and deduplicate simultaneous triggers via `mode: single`.
- **Does not:** Touch lights that are already on (motion cycles or manual lights), manage ongoing motion lighting cycles (pairs with [`smart_night_light`](./smart_night_light.md) `1.0.0` with no special pairing settings needed), or support non-colour lights for `rgb_color` flashes.

## Min HA Version

`2026.12.1` (the features used need at least `2024.10.0`: it uses `triggers:`/`actions:` automation syntax and `action:` sequence steps).

## Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `trigger_sensors` | `entity` (`binary_sensor`, multiple) | required | Binary sensors triggering on `off` → `on` |
| `lights` | `entity` (`light`, multiple) | required | Colour-capable lights to flash |
| `alarm_panel` | `entity` (`alarm_control_panel`) | `""` | Optional alarm panel for armed vs. disarmed colour |
| `disarmed_color` | `color_rgb` | `[0, 255, 0]` | RGB colour when disarmed, `unavailable`/`unknown`, or no panel is configured |
| `armed_color` | `color_rgb` | `[255, 0, 0]` | RGB colour when armed, `arming`, `pending`, or `triggered` |
| `flash_brightness_pct` | `number` (`%`) | `100` | Brightness percentage during each flash |
| `flash_count` | `number` | `3` | Number of flash pulses per trigger |
| `flash_on_time` | `duration` (`enable_millisecond`) | `500 ms` | On-time of each flash pulse |
| `flash_gap` | `duration` (`enable_millisecond`) | `500 ms` | Off gap between flash pulses |
| `confirm_off_retries` | `number` | `2` | Extra off retries after final cleanup (`0` disables) |
| `confirm_off_delay` | `duration` | `2 s` | Delay before each confirm-off retry |

## Behavior

- **Mode:** `single` with `max_exceeded: silent` (sensors opening together produce one flash burst).
- **Trigger:** Any entity in `trigger_sensors` transitions from `off` to `on` (does not fire from `unavailable` or `unknown`).
- **Actions:**
  1. Compute `available_lights` from `lights`, filtering out `unavailable` and `unknown` entities.
  2. Compute `candidates` as `available_lights` whose state is `off` when the alert starts; stop if empty. Lights that are already `on` (from motion cycles or manual control) are never flashed or touched.
  3. Evaluate `alarm_panel`: armed if configured and its state starts with `armed_` or is `triggered`, `arming`, or `pending`. Otherwise (including `disarmed`, `unavailable`, `unknown`, or no panel configured) select `disarmed_color`.
  4. Repeat `flash_count` times:
     - Compute `flash_set` from live state (`candidates` currently `off`) and, if non-empty, call `light.turn_on` with `rgb_color`, `flash_brightness_pct`, and `transition: 0` (`continue_on_error: true` so cleanup proceeds after handled light errors; config errors can still stop the run).
     - Delay `flash_on_time`.
     - Compute `clear_set` from live state (`candidates` currently `on` whose `color_mode` is not `color_temp`) and, if non-empty, call `light.turn_off` with `transition: 0` (`continue_on_error: true`). Any motion cycle that starts during a gap turns the light on in `color_temp`, so it drops out of both `flash_set` and `clear_set` automatically once Home Assistant shows the light `on` in `color_temp`.
     - Delay `flash_gap` when `not repeat.last` (no trailing gap delay after the last flash).
  5. Delay `1 s` after the loop, then recompute `clear_set` once more and call `light.turn_off` (`transition: 0`, `continue_on_error: true`) if non-empty to catch lights whose `on` state was reported late.
  6. Repeat `confirm_off_retries` times (default `2`; skipped when `0`): delay `confirm_off_delay` (default `2 s`), compute `confirm_off_set` (`candidates` currently `off`, or `on` whose `color_mode` is not `color_temp`), and if non-empty call `light.turn_off` (`transition: 0`, `continue_on_error: true`). Lights shown `on` in `color_temp` are never touched.

## Notes, Pairing & Residual Limits

- **Colour mode:** `rgb_color` requires colour-capable lights (RGB, RGBW, XY, etc.). Lights that only support `onoff`, `brightness`, or `color_temp` cannot display the alert colour.
- **Pairs with `smart_night_light` 1.0.0:** No special pairing settings are needed with `smart_night_light` `1.0.0`. Lights already on in a motion cycle are never flashed, and a motion cycle starting during a gap is protected once Home Assistant shows the light `on` in `color_temp`.
- **Residual limits:**
  - A candidate light (off at alert start) that someone switches into a colour mode (`xy`, `hs`, or `rgb`) during the alert (including the confirm-off window) is turned off by `clear_set` or `confirm_off_set`.
  - If another automation (e.g. `smart_night_light`) has a `turn_on` in flight that Home Assistant does not yet show as `on`, the alert may still treat that light as `off` and flash it, and confirm-off retries can send `off` to such a light until Home Assistant shows it `on` in `color_temp` (the motion cycle then ends early; the next motion starts it again). Once Home Assistant shows the light `on` in `color_temp`, the motion cycle is protected.
  - An off light that is flashed may remember the alert colour (and brightness) for a later plain `light.turn_on`, so pass explicit brightness and colour when turning it on elsewhere.
  - Motion detected by `smart_night_light` while a flashed light is lit is ignored, because that blueprint only starts when the light is off. A motion sensor that stays on will not retrigger it.
  - Confirm-off adds about `confirm_off_retries × confirm_off_delay` (default `~4 s`) to the run time; because the automation runs in `mode: single`, another sensor opening during that time is ignored.
  - If a light's off command is lost on every confirm-off retry (or its state report arrives after the confirm-off window), the light can later appear on in the alert colour and is not flashed by subsequent alerts until turned off by hand. That also blocks `smart_night_light`, which needs the light off to start.

## Setup Order

1. Install `blueprints/automation/light_flash_alert/v1/light_flash_alert.yaml`.
2. Create an automation from `Light Flash Alert (1.1.1)` and bind `trigger_sensors`, colour-capable `lights`, and optionally `alarm_panel`.
3. Adjust colours, brightness, flash count, and timings as desired.
