# Lights Based on Sun (Offset Restore)

Implementation documentation for `lights_at_sunset.yaml` (`v1.1.0`).

## Source

- Blueprint: `blueprints/automation/lights_at_sunset/v1/lights_at_sunset.yaml`
- Blueprint README: `blueprints/automation/lights_at_sunset/v1/README_lights_at_sunset_v1.md`
- Changelog: `blueprints/automation/lights_at_sunset/v1/CHANGELOG_lights_at_sunset.md`
- Example: `examples/lights_at_sunset/exterior_lights_automation.yaml`

## Scope

Controls two main exterior light groups (plus an optional accent light group) on a sunset/sunrise offset schedule, with an optional fixed daily turn-on time and automatic restore if lights are manually switched off during the night phase.

- **Does:** Turn all configured lights on (`100%`, `6500 K`) at `sunset - 45 min` and at optional `fixed_on_time`, turn them off at `sunrise + 45 min`, and restore a group if turned off while `sun_phase_sensor` equals `"night"`.
- **Does not:** Adjust color temperature dynamically across the evening or restore `string_lights` independently if only `string_lights` are turned off.

## Min HA Version

`2025.6.0`

## Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `front_lights` | `entity` (`light`, multiple) | required | Primary lights controlled on schedule and restored with `string_lights` |
| `garage_lights` | `entity` (`light`, multiple) | required | Secondary lights controlled on schedule and restored independently |
| `string_lights` | `entity` (`light`, multiple) | `[]` | Optional accent lights turned on with `front_lights` and off at sunrise |
| `sun_phase_sensor` | `entity` (`sensor`) | required | Sun phase sensor; must equal `"night"` for manual-off restore |
| `fixed_on_time` | `time` | `""` (disabled) | Optional fixed daily time to also trigger turn-on (fires at the start of the selected minute; seconds ignored); empty disables the trigger |

## Behavior

- **Mode:** `single`.
- **Triggers:**
  - `sunset_offset`: `sun` sunset, offset `"-00:45:00"`.
  - `sunrise_offset`: `sun` sunrise, offset `"00:45:00"`.
  - `front_door_manual_off`: `front_lights` transitions to `"off"`.
  - `garage_door_manual_off`: `garage_lights` transitions to `"off"`.
  - `now`: `template` trigger using `trigger_variables.fixed_on_time`. When non-empty, fires when `now().hour` and `now().minute` match `today_at(fixed_on_time)` (seconds are ignored; fires at the start of the matching minute); when empty (`""`), evaluates to `false` (no-op).
- **Actions:**
  1. `sunset_offset` or `now`: turns on `front_lights`, `string_lights`, and `garage_lights` at `brightness_pct: 100`, `color_temp_kelvin: 6500`.
  2. `sunrise_offset`: turns off `front_lights`, `string_lights`, and `garage_lights`.
  3. `front_door_manual_off` and `sun_phase_sensor == "night"`: turns on `front_lights` and `string_lights` (`100%`, `6500 K`).
  4. `garage_door_manual_off` and `sun_phase_sensor == "night"`: turns on `garage_lights` (`100%`, `6500 K`).

## Setup Order

1. Confirm a `sensor` entity exists that reports `"night"` during nighttime.
2. Install `blueprints/automation/lights_at_sunset/v1/lights_at_sunset.yaml`.
3. Create an automation from `Lights Based on Sun (Offset Restore) (1.1.0)` and select `front_lights`, `garage_lights`, optional `string_lights`, `sun_phase_sensor`, and optional `fixed_on_time`.
