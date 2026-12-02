# Smart Night Light

Implementation documentation for `smart_night_light.yaml` (`v1.0.0`).

## Source

- Blueprint: `blueprints/automation/smart_night_light/v1/smart_night_light.yaml`
- Blueprint README: `blueprints/automation/smart_night_light/v1/README_smart_night_light_v1.md`
- Changelog: `blueprints/automation/smart_night_light/v1/CHANGELOG_smart_night_light.md`
- Example: `examples/smart_night_light/hallway_automation.yaml`

## Scope

Replaces the built-in local motion/darkness routine on a night light with built-in motion and illuminance sensors (e.g. Third Reality 3RSNL02043Z) without requiring any helper entities or packages.

- **Does:** Turn the light on when motion triggers in a dark room, keep it on while motion continues, turn it off after motion stays clear for the configured on-time (or when the safety timeout expires), apply a brief post-off cooldown, and preserve manual overrides via `context.id`.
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
| `safety_timeout` | `duration` | `00:30:00` | Maximum cycle duration before turning off |
| `enable_entity` | `entity` (`input_boolean`) | `""` | Optional enable toggle; must be `on` if configured |
| `extra_conditions` | `condition` | `[]` | Optional extra conditions checked before turn-on |

## Behavior

- **Mode:** `single` with `max_exceeded: silent`.
- **Trigger:** `motion_sensor` transitions to `on`.
- **Conditions:**
  1. `light_entity` is `off` (if already `on`, manual control is left alone).
  2. `illuminance_sensor` numeric value `<= lux_threshold`, or `unknown`/`unavailable` (treated as dark). Evaluated only before switching on so self-glow from the lit night light does not interfere.
  3. `enable_entity` is `on` (skipped if unset).
  4. `extra_conditions` pass (if configured).
- **Actions:**
  1. Capture the run's `context.id` (`run_context_id`).
  2. Call `light.turn_on` with `brightness_pct`, `color_temp_kelvin`, and `transition: 1`.
  3. Wait with `wait_for_trigger` (`timeout: safety_timeout`, `continue_on_timeout: true`) for whichever occurs first:
     - `motion_sensor` stays `off` for `on_time` (new motion resets the `for` timer).
     - `light_entity` changes externally: `context.id != run_context_id` and either `state == 'off'` (e.g. a physical switch press) or `user_id` / `parent_id` is not `none` (a person, script, or other automation). Device-originated attribute reports (`user_id` and `parent_id` both `none`) are ignored.
     - `safety_timeout` expires.
  4. On external change, `stop` immediately without modifying the light.
  5. On motion clear or safety timeout, verify `light_entity` is still `on` and its current context is not foreign by the same rule, call `light.turn_off` with `transition: 1`, and wait `cooldown`.

## Device Setup Note

Turn off the device's built-in local routine before enabling this automation. Per the manual, any hub command pauses the built-in local routine for 12 hours, so Home Assistant should own the entire cycle rather than mixing device-local triggers with hub commands.

## Known Limit (v1.0.0)

An external command from a script, automation, or person during an active motion cycle — for example, an alert flash and restore — creates a foreign context (`user_id` or `parent_id` not `none`). The active motion run treats this as a manual override, exits via the external-change branch, and leaves the light on until turned off manually.

## Setup Order

1. Disable the built-in local routine on the night light hardware.
2. Install `blueprints/automation/smart_night_light/v1/smart_night_light.yaml`.
3. Create an automation from `Smart Night Light (1.0.0)` and bind `light_entity`, `motion_sensor`, and `illuminance_sensor`.
4. Adjust `lux_threshold`, `brightness_pct`, `color_temp_kelvin`, `on_time`, `cooldown`, or `safety_timeout` if needed.
