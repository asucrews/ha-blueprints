# 6 Speed Ceiling Fan Remote v1

Automation blueprint (`v1.1.0`) for mapping RF remote button events (such as `esphome.rf_code_received` from an ESPHome RF receiver) to ceiling fan helper entities (`input_boolean` for light/fan state and `input_select` for speed preset and direction).

## Files

- `6_speed_fan.yaml` — automation blueprint (`v1.1.0`).
- `CHANGELOG_6_speed_fan.md` — version history.

## What the Blueprint Does

- **Trigger (`mode: single`, `max_exceeded: silent`):**
  - Fires on `rf_event` (default `esphome.rf_code_received`).
- **Variables:**
  - Reads `trigger.event.data.protocol` (`event_protocol`) and `trigger.event.data.code` (`event_code`).
- **Actions (`choose`):**
  - Matches `event_protocol | int == protocol | int` and `event_code | int` against each configured button code:
    - `code_light`: toggles `light_state` (`input_boolean`).
    - `code_fan`: toggles `fan_state` (`input_boolean`).
    - `code_preset_1`–`code_preset_6`: sets `preset_mode` (`input_select`) to `"1"`–`"6"`.
    - `code_direction`: toggles `direction` (`input_select`) between `forward` and `reverse`.

## Helper Prerequisites

Requires four helper entities per ceiling fan:
- `input_boolean` for `light_state`
- `input_boolean` for `fan_state`
- `input_select` for `preset_mode` with options `"1"` through `"6"`
- `input_select` for `direction` with options `forward` and `reverse`

## Key Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `rf_event` | string | `esphome.rf_code_received` | Home Assistant event name emitted by the RF receiver |
| `protocol` | `number` (`1`–`12`) | `4` | RF protocol number to match |
| `light_state` | `entity` (`input_boolean`) | required | Helper tracking ceiling fan light state |
| `fan_state` | `entity` (`input_boolean`) | required | Helper tracking ceiling fan power state |
| `preset_mode` | `entity` (`input_select`) | required | Helper tracking fan speed preset (`"1"`–`"6"`) |
| `direction` | `entity` (`input_select`) | required | Helper tracking fan direction (`forward` / `reverse`) |
| `code_light` | string | required | RF code for toggling the fan light |
| `code_fan` | string | required | RF code for toggling the fan |
| `code_preset_1`–`code_preset_6` | string | required | RF codes for speed presets 1–6 |
| `code_direction` | string | required | RF code for toggling fan direction |

## Setup

1. Create the four required helper entities (`light_state`, `fan_state`, `preset_mode`, `direction`).
2. Capture the RF `protocol` and `code` values for each button on your remote via **Developer Tools → Events** (`esphome.rf_code_received`).
3. Create an automation from `6 Speed Ceiling Fan Remote (1.1.0)` and fill in all helper entities and RF codes.
