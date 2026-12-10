# Light Flash Alert v1

Flashes colour-capable lights that are off when any configured binary sensor transitions from `off` to `on`, picking the flash colour from an optional alarm control panel and leaving lights that are already on untouched.

## Files

- `light_flash_alert.yaml` — automation blueprint (`v1.1.1`).
- `CHANGELOG_light_flash_alert.md` — version history.

## What the Blueprint Does

- **Trigger:** Fires when any sensor in `trigger_sensors` transitions strictly from `off` to `on` (ignoring `unavailable`/`unknown` transitions). Runs in `mode: single` with `max_exceeded: silent` so multiple sensors opening together produce one flash burst.
- **Actions:**
  1. Resolves `available_lights` from `lights` by skipping any entity whose state is `unavailable` or `unknown`.
  2. Filters `available_lights` to `candidates` whose state is `off` when the alert starts, and stops immediately if none are off. Lights already on when the alert starts (from motion cycles or manual control) are never flashed or touched.
  3. Checks the optional `alarm_panel`: if configured and its state starts with `armed_` or is `triggered`, `arming`, or `pending`, selects `armed_color` (default `[255, 0, 0]`); otherwise (including `disarmed`, `unavailable`, `unknown`, or no panel configured) selects `disarmed_color` (default `[0, 255, 0]`).
  4. Repeats `flash_count` times (default `3`):
     - Recomputes `flash_set` (`candidates` whose live state is `off`) and, if non-empty, calls `light.turn_on` with `rgb_color`, `flash_brightness_pct` (default `100%`), and `transition: 0` (`continue_on_error: true` so cleanup proceeds after handled light errors; config errors can still stop the run).
     - Delays `flash_on_time` (default `0.5 s`).
     - Recomputes `clear_set` (`candidates` whose live state is `on` and whose `color_mode` is not `color_temp`) and, if non-empty, calls `light.turn_off` with `transition: 0` (`continue_on_error: true`). Because a motion cycle that starts during a gap turns the light on in `color_temp`, it drops out of both `flash_set` and `clear_set` automatically once Home Assistant shows the light `on` in `color_temp`.
     - Delays `flash_gap` (default `0.5 s`), skipped on `repeat.last` so there is no trailing gap after the final flash.
  5. Waits `1 s` after the loop, then recomputes `clear_set` once more and calls `light.turn_off` (`transition: 0`, `continue_on_error: true`) if non-empty to catch lights whose `on` state was reported late.
  6. Repeats `confirm_off_retries` times (default `2`; skipped when `0`): delays `confirm_off_delay` (default `2 s`), recomputes `confirm_off_set` (`candidates` currently `off`, or `on` with `color_mode != 'color_temp'`), and if non-empty calls `light.turn_off` (`transition: 0`, `continue_on_error: true`). Lights shown `on` in `color_temp` are never touched.

## Notes, Compatibility & Residual Limits

- **Colour mode:** `rgb_color` requires colour-capable lights (such as RGB, RGBW, or XY). Colour-temperature-only or dimmable-only lights cannot display the alert colour.
- **Pairs with `smart_night_light` 1.0.0:** No special pairing settings are needed with `smart_night_light` `1.0.0`. Lights already on in a motion cycle are excluded at the start, and any motion cycle that starts during a gap is protected once Home Assistant shows the light `on` in `color_temp`.
- **Residual limits:**
  - A candidate light (off when the alert starts) that someone switches into a colour mode (`xy`, `hs`, or `rgb`) during the alert (including the confirm-off window) is turned off by `clear_set` or `confirm_off_set`.
  - If another automation (e.g. `smart_night_light`) has a `turn_on` in flight that Home Assistant does not yet show as `on`, the alert may still treat that light as `off` and flash it, and confirm-off retries can send `off` to such a light until Home Assistant shows it `on` in `color_temp` (the motion cycle then ends early; the next motion starts it again). Once Home Assistant shows the light `on` in `color_temp`, the motion cycle is protected.
  - An off light that is flashed may remember the alert colour (and brightness) for a later plain `light.turn_on`, so pass explicit brightness/colour when turning it on elsewhere.
  - Motion detected by `smart_night_light` while a flashed light is lit is ignored, because that blueprint only starts when the light is off. A motion sensor that stays on will not retrigger it.
  - Confirm-off adds about `confirm_off_retries × confirm_off_delay` (default `~4 s`) to the run time; while the automation is still running (`mode: single`), another sensor opening is ignored.
  - If a light's off command is lost on every confirm-off retry (or a state report arrives after the confirm-off window), the light can later show up on in the alert colour and is not flashed by subsequent alerts until turned off by hand. That also blocks `smart_night_light`, which needs the light off to start.
- **Minimum HA version:** `2026.12.1`.

## Key Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `trigger_sensors` | `binary_sensor` (multiple) | — | Binary sensors that trigger on `off` → `on` |
| `lights` | `light` (multiple) | — | Colour-capable lights to flash |
| `alarm_panel` | `alarm_control_panel` | `""` | Optional alarm panel for armed vs. disarmed colour |
| `disarmed_color` | `color_rgb` | `[0, 255, 0]` | RGB colour when disarmed, `unavailable`/`unknown`, or no panel set |
| `armed_color` | `color_rgb` | `[255, 0, 0]` | RGB colour when armed/arming/pending/triggered |
| `flash_brightness_pct` | `number` (`%`) | `100` | Brightness percentage during flashes |
| `flash_count` | `number` | `3` | Number of flash pulses per trigger |
| `flash_on_time` | `duration` | `500 ms` | Duration of each flash pulse |
| `flash_gap` | `duration` | `500 ms` | Off gap between flashes |
| `confirm_off_retries` | `number` | `2` | Extra off retries after final cleanup (`0` disables) |
| `confirm_off_delay` | `duration` | `2 s` | Delay before each confirm-off retry |

## Setup

1. Create an automation from `Light Flash Alert (1.1.1)` in the Home Assistant UI (or YAML).
2. Bind `trigger_sensors` and colour-capable `lights`, and optionally select `alarm_panel`.
3. Adjust colours, brightness, flash count, or timing if needed.
