# LUX Sensor Stable v1

Automation blueprint (`v1.1.0`) that drives a `0` / `100` `input_number` light-permission helper from a room illuminance (`lux`) sensor using configurable day and night thresholds plus optional blind/curtain cover checks.

## Files

- `lux_sensor.yaml` — automation blueprint (`v1.1.0`).
- `CHANGELOG_lux_sensor.md` — version history.

## What the Blueprint Does

- **Trigger (`mode: single`):**
  - Listens for `state_changed` events with `event_data.entity_id: !input lux_sensor`.
- **Optional Delay:**
  - If `lux_sensor_delay | float > 0`, delays for `lux_sensor_delay` seconds before evaluating thresholds.
- **Threshold Selection & Actions:**
  - Uses **night** thresholds (`night_above_lux_level`, `night_below_lux_level`) when:
    - `night_entity` is `'on'`, **or**
    - either optional `cover_blind` or `cover_curtain` is configured and in state `'closed'`.
  - Otherwise uses **day** thresholds (`day_above_lux_level`, `day_below_lux_level`).
  - Sets `light_input_number` via `input_number.set_value`:
    - `100` when `new_state | float > *_above_lux_level | float`.
    - `0` when `new_state | float < *_below_lux_level | float`.
    - Leaves `light_input_number` unchanged inside the hysteresis band between the two thresholds.

## Key Inputs

| Input Group | Input | Type | Default | Purpose |
|---|---|---|---|---|
| `lux_sensor` | `lux_sensor` | `entity` (`sensor`) | required | Illuminance sensor to monitor |
| `lux_sensor` | `lux_sensor_delay` | `number` (`0`–`10` s) | `0` | Optional delay in seconds after a lux event |
| `lux_sensor` | `light_input_number` | `entity` (`input_number`) | required | Target helper set to `0` or `100` |
| `lux_sensor` | `night_entity` | `entity` | `binary_sensor.night` | Entity whose `'on'` state selects night thresholds |
| `light_levels` | `day_above_lux_level` | `number` (`0`–`250` lx) | `0` | Day threshold above which `light_input_number` becomes `100` |
| `light_levels` | `day_below_lux_level` | `number` (`0`–`250` lx) | `0` | Day threshold below which `light_input_number` becomes `0` |
| `light_levels` | `night_above_lux_level` | `number` (`0`–`250` lx) | `0` | Night threshold above which `light_input_number` becomes `100` |
| `light_levels` | `night_below_lux_level` | `number` (`0`–`250` lx) | `0` | Night threshold below which `light_input_number` becomes `0` |
| `window_blinds_or_curtians` | `cover_blind` | `entity` (`cover`) | `''` | Optional blind cover; `'closed'` switches to night thresholds |
| `window_blinds_or_curtians` | `cover_curtain` | `entity` (`cover`) | `''` | Optional curtain cover; `'closed'` switches to night thresholds |

## Setup

1. Create an `input_number` helper (range `0`–`100`) to hold the calculated light level output, and ensure `night_entity` exists (defaults to `binary_sensor.night`).
2. Create an automation from `LUX Sensor Stable (1.1.0)` in the Home Assistant UI (or YAML).
3. Bind `lux_sensor`, `light_input_number`, optional `night_entity` / `cover_blind` / `cover_curtain`, and set day/night lux thresholds.
