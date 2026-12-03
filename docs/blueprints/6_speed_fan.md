# 6 Speed Ceiling Fan Remote

Implementation documentation for `6_speed_fan.yaml` (`v1.1.0`).

## Source

- Blueprint: `blueprints/automation/6_speed_fan/v1/6_speed_fan.yaml`
- Blueprint README: `blueprints/automation/6_speed_fan/v1/README_6_speed_fan_v1.md`
- Changelog: `blueprints/automation/6_speed_fan/v1/CHANGELOG_6_speed_fan.md`
- Example: `examples/6_speed_fan/living_room_automation.yaml`

## Scope

Maps incoming RF remote events (`esphome.rf_code_received` by default) to ceiling fan helper entities so Home Assistant tracks and reacts to physical remote button presses.

- **Does:** Match an RF event type, `protocol`, and per-button `code` to toggle light/fan `input_boolean` helpers, select speed presets `"1"`–`"6"` on an `input_select`, and toggle `forward`/`reverse` direction on an `input_select`.
- **Does not:** Transmit RF commands back to the fan or create the helper entities automatically.

## Min HA Version

`2025.6.0`

## Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `rf_event` | string | `esphome.rf_code_received` | Home Assistant event name to listen for |
| `protocol` | `number` (`1`–`12`) | `4` | RF protocol integer expected in `trigger.event.data.protocol` |
| `light_state` | `entity` (`input_boolean`) | required | Input boolean tracking ceiling fan light state |
| `fan_state` | `entity` (`input_boolean`) | required | Input boolean tracking ceiling fan power state |
| `preset_mode` | `entity` (`input_select`) | required | Input select for fan speed presets (`"1"`–`"6"`) |
| `direction` | `entity` (`input_select`) | required | Input select for fan direction (`forward` / `reverse`) |
| `code_light` | string | required | RF code for toggling the light |
| `code_fan` | string | required | RF code for toggling the fan |
| `code_preset_1` | string | required | RF code for preset speed `1` |
| `code_preset_2` | string | required | RF code for preset speed `2` |
| `code_preset_3` | string | required | RF code for preset speed `3` |
| `code_preset_4` | string | required | RF code for preset speed `4` |
| `code_preset_5` | string | required | RF code for preset speed `5` |
| `code_preset_6` | string | required | RF code for preset speed `6` |
| `code_direction` | string | required | RF code for toggling fan direction |

## Behavior

- **Mode:** `single` with `max_exceeded: silent`.
- **Trigger:** Listens for `trigger: event` on `!input rf_event`.
- **Variables:** Reads `trigger.event.data.protocol` and `trigger.event.data.code`.
- **Actions:** `choose` block matches `(event_protocol | int) == (protocol | int)` together with each button code:
  1. `code_light`: turns `light_state` on if currently `off`, else turns it off.
  2. `code_fan`: turns `fan_state` on if currently `off`, else turns it off.
  3. `code_preset_1`–`code_preset_6`: selects option `"1"`–`"6"` on `preset_mode`.
  4. `code_direction`: sets `direction` to `reverse` if currently `forward`, else `forward`.

## Setup Order

1. Create the required `input_boolean` (`light_state`, `fan_state`) and `input_select` (`preset_mode` with `"1"`–`"6"`, `direction` with `forward`/`reverse`) helpers.
2. Observe your RF remote events in **Developer Tools → Events** (`esphome.rf_code_received`) to record `protocol` and each button's `code`.
3. Install `blueprints/automation/6_speed_fan/v1/6_speed_fan.yaml`.
4. Create an automation from `6 Speed Ceiling Fan Remote (1.1.0)` and populate all helpers and button codes.
