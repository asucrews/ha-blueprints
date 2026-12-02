# Smart Night Light v1

Motion-activated night light automation with pre-turn-on illuminance gating, motion-clear hold extension, context-ID manual override detection, and a post-off cooldown — designed for a night light with built-in motion and illuminance sensors, e.g. Third Reality 3RSNL02043Z. No helper entities or packages are required.

## Files

- `smart_night_light.yaml` — automation blueprint (`v1.0.0`).
- `CHANGELOG_smart_night_light.md` — version history.

## What the Blueprint Does

- **Trigger:** Fires when `motion_sensor` transitions to `on`. Runs in `mode: single` with `max_exceeded: silent`.
- **Conditions (before switching on):**
  - `light_entity` is `off` (if already `on`, manual control wins and nothing runs).
  - `illuminance_sensor` is at or below `lux_threshold` (if `unknown` or `unavailable`, treated as dark). Checked only before switch-on so self-glow while lit never interferes.
  - `enable_entity` is `on` (when configured).
  - `extra_conditions` pass (when configured).
- **Actions:**
  1. Turns on `light_entity` with `brightness_pct`, `color_temp_kelvin`, and `transition: 1`.
  2. Waits via `wait_for_trigger` for whichever happens first:
     - `motion_sensor` stays `off` for `on_time` (new motion restarts the `for` timer, extending the light while moving).
     - `light_entity` changes externally — either becoming `off` with `context.id != run_context_id` (e.g. a physical switch press) or changing with a foreign context (`context.id != run_context_id` and `user_id` or `parent_id` set, i.e. a person, script, or other automation). Device-originated attribute reports (`user_id` and `parent_id` both `none`) are ignored.
     - `safety_timeout` expires.
  3. On external change, stops immediately without touching the light.
  4. On motion clear or safety timeout, verifies `light_entity` is still `on` and its current context is not foreign by the same rule, turns it off with `transition: 1`, and waits `cooldown` before allowing another trigger.

## Device Setup Note

Turn off the device's built-in local routine before enabling this automation. Per the manual, any hub command pauses the device's built-in local routine for 12 hours, so Home Assistant should manage the full motion/darkness cycle.

## Known Limit (v1.0.0)

An external command from a script, automation, or person during an active cycle — for example, an alert flash and restore — creates a foreign context (`user_id` or `parent_id` set). The active motion run treats this as a manual override, exits via the external-change branch, and leaves the light on.

## Key Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `light_entity` | `light` | — | Night light entity to control |
| `motion_sensor` | `binary_sensor` (`motion`) | — | Motion sensor that triggers and extends the light |
| `illuminance_sensor` | `sensor` (`illuminance`) | — | Illuminance sensor checked before turn-on |
| `lux_threshold` | `number` (`lx`) | `3` | Maximum illuminance allowed to turn on |
| `brightness_pct` | `number` (`%`) | `30` | Brightness percentage on turn-on |
| `color_temp_kelvin` | `color_temp` (`kelvin`) | `2200` | Colour temperature in Kelvin on turn-on |
| `on_time` | `duration` | `00:02:00` | Motion-clear delay before turning off |
| `cooldown` | `duration` | `00:00:05` | Post-off cooldown delay |
| `safety_timeout` | `duration` | `00:30:00` | Maximum on-time if motion never clears |
| `enable_entity` | `input_boolean` | `""` | Optional enable toggle |
| `extra_conditions` | `condition` | `[]` | Optional additional conditions |

## Setup

1. Disable the device's built-in local routine on the night light.
2. Create an automation from `Smart Night Light (1.0.0)` in the Home Assistant UI (or YAML).
3. Bind `light_entity`, `motion_sensor`, and `illuminance_sensor`, and adjust thresholds or timing as needed.
