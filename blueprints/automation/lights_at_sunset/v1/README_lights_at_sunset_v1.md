# Lights Based on Sun (Offset Restore) v1

Automation blueprint (`v1.1.0`) for sun-offset exterior lighting with night-phase manual-off restore and an optional fixed daily turn-on time. No helper entities are required beyond a sun phase `sensor` entity whose state reports `"night"`.

## Files

- `lights_at_sunset.yaml` — automation blueprint (`v1.1.0`).
- `CHANGELOG_lights_at_sunset.md` — version history.

## What the Blueprint Does

- **Triggers (`mode: single`):**
  1. `sunset_offset`: `sun` sunset with `-00:45:00` offset.
  2. `sunrise_offset`: `sun` sunrise with `00:45:00` offset.
  3. `front_door_manual_off`: any entity in `front_lights` transitions to `"off"`.
  4. `garage_door_manual_off`: any entity in `garage_lights` transitions to `"off"`.
  5. `now`: `template` trigger evaluating `fixed_on_time` (when non-empty, matches `now().hour` and `now().minute` against `today_at(fixed_on_time)` so it fires at the start of the selected minute; seconds ignored; when empty `""`, always `false` / disabled).
- **Actions (`choose`):**
  - On `sunset_offset` or `now`: turns on `front_lights`, `string_lights`, and `garage_lights` at `brightness_pct: 100` and `color_temp_kelvin: 6500`.
  - On `sunrise_offset`: turns off `front_lights`, `string_lights`, and `garage_lights`.
  - On `front_door_manual_off` when `sun_phase_sensor` is `"night"`: turns `front_lights` and `string_lights` back on (`100%`, `6500 K`).
  - On `garage_door_manual_off` when `sun_phase_sensor` is `"night"`: turns `garage_lights` back on (`100%`, `6500 K`).

## Key Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `front_lights` | `entity` (`light`, multiple) | required | Primary light group turned on/off and restored with `string_lights` |
| `garage_lights` | `entity` (`light`, multiple) | required | Secondary light group turned on/off and restored independently |
| `string_lights` | `entity` (`light`, multiple) | `[]` | Optional accent lights controlled alongside `front_lights` |
| `sun_phase_sensor` | `entity` (`sensor`) | required | Sensor whose `"night"` state enables manual-off restore |
| `fixed_on_time` | `time` | `""` (disabled) | Optional daily time to also turn all lights on (fires at the start of the selected minute; seconds ignored) |

## Setup

1. Ensure you have a sun phase `sensor` entity that reports `"night"` during nighttime hours.
2. Create an automation from `Lights Based on Sun (Offset Restore) (1.1.0)` in the Home Assistant UI (or YAML).
3. Bind `front_lights`, `garage_lights`, optional `string_lights`, and `sun_phase_sensor`.
4. Optionally set `fixed_on_time` (for example `"20:00:00"`), or leave it empty to rely solely on the sunset offset trigger.
