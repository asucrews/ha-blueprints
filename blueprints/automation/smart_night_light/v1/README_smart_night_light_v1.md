# Smart Night Light v1

Motion-activated night light automation with pre-turn-on illuminance gating, motion-clear hold extension, context-ID manual override detection, and a post-off cooldown — designed for a night light with built-in motion and illuminance sensors, e.g. Third Reality 3RSNL02043Z. No helper entities or packages are required.

## Files

- `smart_night_light.yaml` — automation blueprint (`v1.0.0`).
- `CHANGELOG_smart_night_light.md` — version history.

## What the Blueprint Does

- **Trigger:** Fires when `motion_sensor` transitions to `on`. Runs in `mode: single` with `max_exceeded: silent`.
- **Conditions (before switching on):**
  - `light_entity` is `off` (if already `on`, manual control wins and nothing runs).
  - `illuminance_sensor` is at or below `lux_threshold`; `unknown` or `unavailable` illuminance states count as dark. Checked only before switch-on so self-glow while lit never interferes.
  - `enable_entity` is `on` (when configured).
  - `extra_conditions` pass (when configured).
- **Actions:**
  1. Turns on `light_entity` with `brightness_pct`, `color_temp_kelvin`, and `transition: 1`, anchoring `safety_timeout` at switch-on.
  2. Loops until `motion_sensor` has been clear for `on_time` (counting from the last motion-off, including a short pulse that already cleared during switch-on) or `safety_timeout` expires:
     - If `motion_sensor` is `on`, waits for it to turn `off` or for an external change on `light_entity`, bounded by the remaining `safety_timeout`.
     - Waits up to the remaining `on_time` (capped by the remaining `safety_timeout`) for `motion_sensor` to turn `on` again (which re-arms the wait) or for an external change on `light_entity`.
     - An external change on `light_entity` is either becoming `off` with `context.id != run_context_id` (e.g. a physical switch press) or changing with a foreign context (`context.id != run_context_id` and `user_id` or `parent_id` set, i.e. a person, script, or other automation). Device-originated attribute reports (`user_id` and `parent_id` both `none`) are ignored.
  3. On external change, stops immediately without touching the light.
  4. Once motion has stayed clear for `on_time` or `safety_timeout` expires, verifies `light_entity` is still `on` and its current context is not foreign by the same rule, turns it off with `transition: 1`, and waits `cooldown` before allowing another trigger.

## Device Setup Note

Turn off the device's built-in local routine before enabling this automation. Per the manual, any hub command pauses the device's built-in local routine for 12 hours, so Home Assistant should manage the full motion/darkness cycle.

## Known Limit (v1.0.0)

An external command from a script, automation, or person during an active cycle — for example, an alert flash and restore — creates a foreign context (`user_id` or `parent_id` set). The active motion run treats this as a manual override, exits via the external-change branch, and leaves the light on.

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
| `safety_timeout` | `duration` | `00:30:00` | Maximum on-time if motion never clears |
| `enable_entity` | `input_boolean` | `""` | Optional enable toggle |
| `extra_conditions` | `condition` | `[]` | Optional additional conditions |

## Setup

1. Disable the device's built-in local routine on the night light.
2. Create an automation from `Smart Night Light (1.0.0)` in the Home Assistant UI (or YAML).
3. Bind `light_entity`, `motion_sensor`, and `illuminance_sensor`, and adjust thresholds or timing as needed.
