# Smart Night Light

Implementation documentation for `smart_night_light.yaml` (`v1.0.0`).

## Source

- Blueprint: `blueprints/automation/smart_night_light/v1/smart_night_light.yaml`
- Blueprint README: `blueprints/automation/smart_night_light/v1/README_smart_night_light_v1.md`
- Changelog: `blueprints/automation/smart_night_light/v1/CHANGELOG_smart_night_light.md`
- Example: `examples/smart_night_light/hallway_automation.yaml`

## Scope

Replaces the built-in local motion/darkness routine on a night light with built-in motion and illuminance sensors (e.g. Third Reality 3RSNL02043Z) without requiring any helper entities or packages.

- **Does:** Turn the light on when motion triggers in a dark room, keep it on while motion continues, turn it off after motion stays clear for the configured on-time (or when the safety timeout expires), apply a brief post-off cooldown, and preserve manual overrides detected from visible changes in on/off state, brightness, or colour.
- **Does not:** Manage multi-room chaining, room occupancy helpers, or alert flashes.

## Min HA Version

`2024.11.0` (uses `triggers:`/`actions:` automation syntax and `color_temp` selector with `unit: kelvin`).

## Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `light_entity` | `entity` (`light`) | required | Night light entity to control |
| `motion_sensor` | `entity` (`binary_sensor`, `motion`) | required | Motion sensor that triggers and extends the cycle |
| `illuminance_sensor` | `entity` (`sensor`, `illuminance`) | required | Illuminance sensor checked before turn-on |
| `lux_threshold` | `number` (`lx`) | `3` | Maximum illuminance allowed to turn on (`unknown`/`unavailable` counts as dark) |
| `brightness_pct` | `number` (`%`) | `30` | Brightness percentage applied on turn-on |
| `color_temp_kelvin` | `color_temp` (`kelvin`) | `2200` | Colour temperature in Kelvin applied on turn-on |
| `on_time` | `duration` | `00:02:00` | Motion-clear hold time before turning off |
| `cooldown` | `duration` | `00:00:05` | Post-off cooldown delay before the next run can start |
| `safety_timeout` | `duration` | `00:30:00` | Maximum cycle duration before turning off (minimum effective `10 s`) |
| `enable_entity` | `entity` (`input_boolean`) | `""` | Optional enable toggle; must be `on` if configured |
| `extra_conditions` | `condition` | `[]` | Optional extra conditions checked before turn-on |

## Behavior

- **Mode:** `single` with `max_exceeded: silent`.
- **Trigger:** `motion_sensor` transitions to `on`.
- **Conditions:**
  1. `light_entity` is `off` (if already `on`, manual control is left alone).
  2. `light_entity` supports colour temperature (`'color_temp'` in `supported_color_modes`) and `color_temp_kelvin` is within its `min_color_temp_kelvin` to `max_color_temp_kelvin` range; otherwise the automation does nothing.
  3. `illuminance_sensor` numeric value `<= lux_threshold`, or `unknown`/`unavailable` counts as dark. Evaluated only before switching on so self-glow from the lit night light does not interfere.
  4. `enable_entity` is `on` (skipped if unset).
  5. `extra_conditions` pass (if configured).
- **Actions:**
  1. Compute `target_brightness` (`round(brightness_pct * 2.55)`) and `target_kelvin` (`round(color_temp_kelvin)`), and convert `on_time` and `safety_timeout` durations to seconds.
  2. Call `light.turn_on` with `brightness_pct`, `color_temp_kelvin`, and `transition: 1`, and record `cycle_start` so `safety_timeout` (clamped to a minimum effective `10 s` to cover the `5 s` startup wait) caps the entire cycle from switch-on.
  3. Repeat until `safety_timeout` expires or `motion_sensor` is `off` with `now() - last_changed >= on_time`:
     - If `light_entity` is `off`, `stop` immediately (a light turned off by anything ends the cycle).
     - Wait via `wait_template` until `motion_sensor` is `off` (or `light_entity` is `off`), bounded by remaining `safety_timeout`. Because `wait_template` is level-aware, a short pulse that already cleared returns immediately, and `unknown`/`unavailable` motion is never treated as clear (holding the light until `safety_timeout` expires). Stop immediately if `light_entity` turned `off`.
     - Compute remaining `on_time` from `motion_sensor`'s `last_changed` (only when `off`), then wait up to `min(remaining on_time, remaining safety_timeout)` via `wait_for_trigger` for `motion_sensor` `not_to: "off"` or `light_entity` `to: "off"`. If `light_entity` turned `off`, `stop` immediately.
  4. Once the loop completes, check that `light_entity` is still `on` and at the automation's target state (`color_mode == 'color_temp'`, brightness within `±3` of `target_brightness`, and `color_temp_kelvin` within `±60 K` of `target_kelvin`). Any visible change in on/off, brightness, or colour is treated as a manual override and left alone; otherwise call `light.turn_off` with `transition: 1`, then wait `cooldown`.

## Device Setup Note

Turn off the device's built-in local routine before enabling this automation. Per the manual, any hub command pauses the built-in local routine for 12 hours, so Home Assistant should own the entire cycle rather than mixing device-local triggers with hub commands.

## Known Limit (v1.0.0)

An external command during an active motion cycle that restores the exact same brightness and colour temperature (within the matching tolerance) is treated as still automation-owned. A `turn_on` that changes nothing while the light is already on (for example a group "all on" script) also counts as automation-owned, so the light still turns off at the end of the cycle.

## Setup Order

1. Disable the built-in local routine on the night light hardware.
2. Install `blueprints/automation/smart_night_light/v1/smart_night_light.yaml`.
3. Create an automation from `Smart Night Light (1.0.0)` and bind `light_entity`, `motion_sensor`, and `illuminance_sensor`.
4. Adjust `lux_threshold`, `brightness_pct`, `color_temp_kelvin`, `on_time`, `cooldown`, or `safety_timeout` if needed.
