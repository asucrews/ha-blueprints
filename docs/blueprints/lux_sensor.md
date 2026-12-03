# LUX Sensor Stable

Implementation documentation for `lux_sensor.yaml` (`v1.1.0`).

## Source

- Blueprint: `blueprints/automation/lux_sensor/v1/lux_sensor.yaml`
- Blueprint README: `blueprints/automation/lux_sensor/v1/README_lux_sensor_v1.md`
- Changelog: `blueprints/automation/lux_sensor/v1/CHANGELOG_lux_sensor.md`
- Example: `examples/lux_sensor/living_room_automation.yaml`

## Scope

Evaluates a room illuminance (`lux`) sensor against separate day and night hysteresis thresholds (with optional blind/curtain cover overrides) and writes `0` or `100` to an `input_number` helper.

- **Does:** Set `light_input_number` to `100` when lux rises above the active `above` threshold or `0` when lux drops below the active `below` threshold, using night thresholds when `night_entity` is `'on'` or an optional cover is `'closed'`.
- **Does not:** Control lights directly or compute lux deltas between indoor/outdoor sensors (see `lux_sensor_sync` for delta-based inference).

## Min HA Version

`2026.1.0`

## Inputs

| Input Group | Input | Type | Default | Purpose |
|---|---|---|---|---|
| `lux_sensor` | `lux_sensor` | `entity` (`sensor`) | required | Illuminance sensor triggering evaluation |
| `lux_sensor` | `lux_sensor_delay` | `number` (`0`–`10` s) | `0` | Optional delay in seconds before evaluating thresholds |
| `lux_sensor` | `light_input_number` | `entity` (`input_number`) | required | Target helper set to `0` or `100` |
| `lux_sensor` | `night_entity` | `entity` | `binary_sensor.night` | Entity whose `'on'` state selects night thresholds |
| `light_levels` | `day_above_lux_level` | `number` (`0`–`250` lx) | `0` | Day threshold to set `100` |
| `light_levels` | `day_below_lux_level` | `number` (`0`–`250` lx) | `0` | Day threshold to set `0` |
| `light_levels` | `night_above_lux_level` | `number` (`0`–`250` lx) | `0` | Night threshold to set `100` |
| `light_levels` | `night_below_lux_level` | `number` (`0`–`250` lx) | `0` | Night threshold to set `0` |
| `window_blinds_or_curtians` | `cover_blind` | `entity` (`cover`) | `''` | Optional blind cover; `'closed'` uses night thresholds |
| `window_blinds_or_curtians` | `cover_curtain` | `entity` (`cover`) | `''` | Optional curtain cover; `'closed'` uses night thresholds |

## Behavior

- **Mode:** `single`.
- **Trigger:** `state_changed` event filtered by `event_data.entity_id: !input lux_sensor`.
- **Actions:**
  1. Reads `new_state` and `old_state` from `trigger.event.data`.
  2. If `lux_sensor_delay | float > 0`, delays for `lux_sensor_delay` seconds.
  3. Checks if `night_entity` is `'on'`:
     - If `'on'`, evaluates `new_state` against `night_above_lux_level` (`100`) and `night_below_lux_level` (`0`).
     - Otherwise, checks if `cover_blind` or `cover_curtain` is non-empty and `is_state(..., 'closed')`; if true, evaluates night thresholds, else evaluates `day_above_lux_level` (`100`) and `day_below_lux_level` (`0`).

## Setup Order

1. Create an `input_number` helper (for example `input_number.living_room_light_level`, range `0`–`100`).
2. Install `blueprints/automation/lux_sensor/v1/lux_sensor.yaml`.
3. Create an automation from `LUX Sensor Stable (1.1.0)` and bind `lux_sensor`, `light_input_number`, `night_entity` (defaults to `binary_sensor.night`), optional covers, and day/night thresholds.
