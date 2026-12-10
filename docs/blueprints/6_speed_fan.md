# 6 Speed Ceiling Fan Remote

Implementation documentation for `6_speed_fan.yaml` (`v1.2.1`).

## Source

- Blueprint: `blueprints/automation/6_speed_fan/v1/6_speed_fan.yaml`
- Package template: `blueprints/automation/6_speed_fan/v1/6_speed_fan_package_template.yaml`
- Blueprint README: `blueprints/automation/6_speed_fan/v1/README_6_speed_fan_v1.md`
- Changelog: `blueprints/automation/6_speed_fan/v1/CHANGELOG_6_speed_fan.md`
- Example: `examples/6_speed_fan/living_room_automation.yaml`

## Scope

Maps incoming RF remote events (`esphome.rf_code_received` by default) to ceiling fan helper entities so Home Assistant tracks physical remote button presses, with optional echo filtering for Home Assistant's own RF transmissions and optional override/blocker/condition gating.

- **Does:** Match an RF event type, `protocol` (`0` = any, `1`–`12` = exact), and per-button `code` list (single code, comma/space-separated string, or YAML list) to toggle `light_state` (`input_boolean` or `input_number`), toggle `fan_state` (`input_boolean`), select speed presets `"1"`–`"6"` on `preset_mode` (and optionally turn `fan_state` on and set `percentage` to `(n * 100 / 6) | int`), and toggle `forward`/`reverse` on `direction`.
- **Does not:** Transmit RF commands back to the fan or create the helper entities automatically.

## Min HA Version

`2026.12.1`

## Inputs

| Input Group | Input | Type | Default | Purpose |
|---|---|---|---|---|
| `event` | `rf_event` | `text` | `esphome.rf_code_received` | Home Assistant event name to listen for |
| `event` | `protocol` | `number` (`0`–`12`) | `4` | RF protocol integer expected in `trigger.event.data.protocol` (`0` matches any) |
| `helpers` | `light_state` | `entity` (`input_boolean` / `input_number`) | `""` | Helper tracking ceiling fan light state |
| `helpers` | `fan_state` | `entity` (`input_boolean`) | `""` | Helper tracking ceiling fan power state |
| `helpers` | `preset_mode` | `entity` (`input_select`) | `""` | Input select for fan speed presets (`"1"`–`"6"`) |
| `helpers` | `percentage` | `entity` (`input_number`) | `""` | Optional input number updated to `(n * 100 / 6) | int` on preset presses |
| `helpers` | `direction` | `entity` (`input_select`) | `""` | Input select for fan direction (`forward` / `reverse`) |
| `rf_codes` | `code_light` | `text` | `""` | RF code(s) for toggling the light |
| `rf_codes` | `code_fan` | `text` | `""` | RF code(s) for toggling the fan |
| `rf_codes` | `code_preset_1` | `text` | `""` | RF code(s) for preset speed `1` |
| `rf_codes` | `code_preset_2` | `text` | `""` | RF code(s) for preset speed `2` |
| `rf_codes` | `code_preset_3` | `text` | `""` | RF code(s) for preset speed `3` |
| `rf_codes` | `code_preset_4` | `text` | `""` | RF code(s) for preset speed `4` |
| `rf_codes` | `code_preset_5` | `text` | `""` | RF code(s) for preset speed `5` |
| `rf_codes` | `code_preset_6` | `text` | `""` | RF code(s) for preset speed `6` |
| `rf_codes` | `code_direction` | `text` | `""` | RF code(s) for toggling fan direction |
| `echo_filter` | `ignore_entity` | `entity` (`script` / `automation`) | `""` | Optional entity whose recent `last_triggered` suppresses echo events |
| `echo_filter` | `ignore_seconds` | `number` (`0`–`30` s) | `0` | Window after `ignore_entity` triggers during which RF events are ignored |
| `controls` | `automation_override` | `entity` (`input_boolean`) | `[]` | When ON, skips RF presses (unavailable/unknown counts as OFF) |
| `controls` | `blocking_entities` | `entity` (`input_boolean` / `binary_sensor`, `multiple: true`) | `[]` | When any is ON, skips RF presses (unavailable/unknown counts as OFF) |
| `controls` | `extra_conditions` | `condition` | `[]` | Additional conditions checked before running the matched button action |

## Behavior

- **Mode:** `single` with `max_exceeded: silent` (drops overlapping RF events arriving while an action is still running instead of queuing stale presses).
- **Triggers:** Listens for `trigger: event` on `!input rf_event` with `id: rf_code`.
- **Variables:** Safely resolves `trigger_id` (`manual` if undefined), helper entity IDs, `override_ok`, `blockers_ok`, `echo_ok`, and `matched_button` (`light`, `fan`, `preset_1`–`preset_6`, `direction`, or `unmatched`) directly from raw `!input` values and `trigger.event.data`.
- **Conditions:** Checks `trigger_id == 'rf_code'`, `override_ok`, `blockers_ok`, `echo_ok`, and `matched_button != 'unmatched'` (`extra_conditions` is evaluated once in `actions:` rather than here so time-sensitive or non-deterministic conditions cannot pass one check and fail the other).
- **Actions:** Runs one shared guard sequence (manual-run guard, override/blockers, echo filter, `matched_button != 'unmatched'`, and single `extra_conditions` check), then branches on `matched_button` with `choose`:
  1. `light`: skips if `light_state` is empty or unavailable/non-numeric; toggles `input_boolean` (`off`/`on`) or `input_number` (`> min` → `min`, else `max`, defaulting to `0`/`100`).
  2. `fan`: skips if `fan_state` is empty or unavailable/unknown; toggles `input_boolean`.
  3. `preset_1`–`preset_6`: selects option `"1"`–`"6"` on `preset_mode` (when configured and available); when `percentage` is configured, turns `fan_state` on (if configured, available, and currently off) and sets `percentage` (if available and numeric) to `(n * 100 / 6) | int` (`16`, `33`, `50`, `66`, `83`, `100`).
  4. `direction`: skips if `direction` is empty or unavailable/unknown; sets `reverse` if currently `forward`, else `forward`.

## Known Limits

- Helper-tracked toggles (`light_state`, `fan_state`, `direction`) invert if a physical remote press is missed or doubled.
- Every listener using the same `ignore_entity` drops **all** presses during the `ignore_seconds` window, including genuine handheld presses for other fans. For toggle buttons (`light_state`, `fan_state`, `direction`), a dropped press leaves the helper inverted: later toggle presses flip both the device and the helper, so they stay out of step until the helper is corrected some other way (set manually, or by another source such as a lux automation for the light). Presets recover on the next preset press.
- Rapid presses of the same button within the RF receiver firmware's ~1.5 s window count as a single press.
- Runs in `mode: single` (`max_exceeded: silent`): an RF event arriving while a previous action is still running is dropped.
- A manual Run from the UI does nothing, because the actions only run for an `rf_code` trigger.

## Setup Order

1. Create the helper entities you want to drive (`light_state`, `fan_state`, `preset_mode`, optional `percentage`, `direction`) using [`blueprints/automation/6_speed_fan/v1/6_speed_fan_package_template.yaml`](../../blueprints/automation/6_speed_fan/v1/6_speed_fan_package_template.yaml) (or create Helpers in the UI).
2. Observe your RF remote events in **Developer Tools → Events** (`esphome.rf_code_received`) to record `protocol` and each button's `code`(s). Use `protocol: 0` if your receiver emits varying protocol numbers for the remote.
3. Install `blueprints/automation/6_speed_fan/v1/6_speed_fan.yaml`.
4. Create an automation from `6 Speed Ceiling Fan Remote (1.2.1)` and populate the helpers, button codes, and optional echo filter / controls.
