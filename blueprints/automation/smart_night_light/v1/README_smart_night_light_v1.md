# Smart Night Light v1

Motion-activated night light automation with pre-turn-on illuminance gating, level-based motion-clear hold extension, state-based manual override detection, and a post-off cooldown — designed for a night light with built-in motion and illuminance sensors, e.g. Third Reality 3RSNL02043Z. No helper entities or packages are required.

## Files

- `smart_night_light.yaml` — automation blueprint (`v1.0.0`).
- `CHANGELOG_smart_night_light.md` — version history.

## What the Blueprint Does

- **Trigger:** Fires when `motion_sensor` transitions to `on`. Runs in `mode: single` with `max_exceeded: silent`.
- **Conditions (before switching on):**
  - `light_entity` is `off` (if already `on`, manual control wins and nothing runs).
  - `light_entity` supports colour temperature (`'color_temp'` in `supported_color_modes`) with `color_temp_kelvin` within its `min_color_temp_kelvin` to `max_color_temp_kelvin` range; otherwise the automation does nothing.
  - `illuminance_sensor` is at or below `lux_threshold`; `unknown` or `unavailable` illuminance states count as dark. Checked only before switch-on so self-glow while lit never interferes.
  - `enable_entity` is `on` (when configured).
  - `extra_conditions` pass (when configured).
- **Actions:**
  1. Turns on `light_entity` with `brightness_pct`, `color_temp_kelvin`, and `transition: 1`, anchoring `safety_timeout` (minimum effective `10 s`) at switch-on.
  2. Runs a level-based loop until `motion_sensor` has stayed `off` for `on_time` (counting from `motion_sensor`'s `last_changed`, including a short pulse that already cleared during switch-on) or `safety_timeout` expires:
     - Stops immediately if `light_entity` is `off` (a light turned off by anything ends the cycle).
     - Waits via a level-aware template until `motion_sensor` is `off` (or `light_entity` turns `off`), bounded by the remaining `safety_timeout`. Unknown or unavailable motion is never treated as clear, so it holds the light until `safety_timeout` expires.
     - Computes the remaining hold from `motion_sensor`'s `last_changed` (when `off`) and waits up to `min(remaining on_time, remaining safety_timeout)` for `motion_sensor` to leave `off` (`not_to: "off"`) or `light_entity` to turn `off`.
  3. At the end of the cycle, checks whether `light_entity` is still `on` and at the automation's target state (`color_mode == 'color_temp'`, brightness within `±3` of `round(brightness_pct * 2.55)`, and `color_temp_kelvin` within `±60 K` of `color_temp_kelvin`).
  4. Any visible change in on/off, brightness, or colour is treated as a manual override and left alone; otherwise turns `light_entity` off with `transition: 1` and waits `cooldown` before allowing another trigger.

## Device Setup Note

Turn off the device's built-in local routine before enabling this automation. Per the manual, any hub command pauses the device's built-in local routine for 12 hours, so Home Assistant should manage the full motion/darkness cycle.

## Known Limit (v1.0.0)

An external command during an active cycle that restores the exact same brightness and colour temperature (within the matching tolerance) is treated as still automation-owned. A `turn_on` that changes nothing while the light is already on (for example a group "all on" script) also counts as automation-owned, so the light still turns off at the end of the cycle.

## Key Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `light_entity` | `light` | — | Night light entity to control |
| `motion_sensor` | `binary_sensor` (`motion`) | — | Motion sensor that triggers and extends the light |
| `illuminance_sensor` | `sensor` (`illuminance`) | — | Illuminance sensor checked before turn-on (`unknown`/`unavailable` counts as dark) |
| `lux_threshold` | `number` (`lx`) | `3` | Maximum illuminance allowed to turn on (`unknown`/`unavailable` counts as dark) |
| `brightness_pct` | `number` (`%`) | `30` | Brightness percentage on turn-on |
| `color_temp_kelvin` | `color_temp` (`kelvin`) | `2200` | Colour temperature in Kelvin on turn-on |
| `on_time` | `duration` | `00:02:00` | Motion-clear delay before turning off |
| `cooldown` | `duration` | `00:00:05` | Post-off cooldown delay |
| `safety_timeout` | `duration` | `00:30:00` | Maximum on-time if motion never clears (minimum effective `10 s`) |
| `enable_entity` | `input_boolean` | `""` | Optional enable toggle |
| `extra_conditions` | `condition` | `[]` | Optional additional conditions |

## Setup

1. Disable the device's built-in local routine on the night light.
2. Create an automation from `Smart Night Light (1.0.0)` in the Home Assistant UI (or YAML).
3. Bind `light_entity`, `motion_sensor`, and `illuminance_sensor`, and adjust thresholds or timing as needed.
