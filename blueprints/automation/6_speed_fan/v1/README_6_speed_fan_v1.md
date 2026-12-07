# 6 Speed Ceiling Fan Remote v1

Automation blueprint (`v1.2.0`) for mapping RF remote button events (such as `esphome.rf_code_received` from an ESPHome RF receiver) to ceiling fan helper entities (`input_boolean` or `input_number` for light state, `input_boolean` for fan power, `input_select` for speed preset and direction, and optional `input_number` for speed percentage), with optional echo filtering and override/blocker/condition gating.

## Files

- `6_speed_fan.yaml` — automation blueprint (`v1.2.0`).
- `6_speed_fan_package_template.yaml` — companion helper package template (`input_boolean`, `input_number`, `input_select`).
- `CHANGELOG_6_speed_fan.md` — version history.

## What the Blueprint Does

- **Trigger (`mode: single`, `max_exceeded: silent`):**
  - Fires on `rf_event` (default `esphome.rf_code_received`, trigger ID `rf_code`). Overlapping RF events arriving while an action is still running are dropped instead of queuing stale presses.
- **Matching & Echo Filter:**
  - Checks `automation_override`, `blocking_entities`, `echo_ok` (skips the event if `ignore_entity` `last_triggered` is within `ignore_seconds`), and `matched_button` in top-level `conditions:`, then evaluates `extra_conditions` once in `actions:`.
  - Matches `trigger.event.data.protocol` against `protocol` (`0` matches any protocol; `1`–`12` requires an exact integer match) and `trigger.event.data.code` against each button's code(s) (single integer, comma/space-separated string, or YAML list) in order: `light`, `fan`, `preset_1`–`preset_6`, `direction`.
- **Actions:**
  - Enforces one shared guard sequence (manual-run guard, override/blockers, echo filter, matched button check, and single `extra_conditions` evaluation) before branching on `matched_button` via `choose`:
    - `light`: toggles `light_state` (`input_boolean` `off`/`on`, or `input_number` between `min` and `max` attributes defaulting to `0`/`100`; unavailable/non-numeric stops cleanly).
    - `fan`: toggles `fan_state` (`input_boolean`; unavailable/unknown stops cleanly).
    - `preset_1`–`preset_6`: sets `preset_mode` (`input_select`) to `"1"`–`"6"`; when `percentage` is set, also turns `fan_state` on (if configured and currently off) and sets `percentage` to `(n * 100 / 6) | int` (`16`, `33`, `50`, `66`, `83`, `100`).
    - `direction`: toggles `direction` (`input_select`) between `forward` and `reverse` (unavailable/unknown stops cleanly).
  - Any unmapped button code or empty helper is skipped safely, and a manual Run from the UI is a safe no-op.

## Helper Prerequisites

Helpers are all optional (unmapped helpers are skipped):
- `input_boolean` or `input_number` (`0`–`100`) for `light_state`
- `input_boolean` for `fan_state`
- `input_select` for `preset_mode` with options `"1"` through `"6"` (and optionally `"off"`)
- `input_number` (`0`–`100`) for `percentage` (optional)
- `input_select` for `direction` with options `forward` and `reverse`

## Key Inputs

| Input Group | Input | Type | Default | Purpose |
|---|---|---|---|---|
| `event` | `rf_event` | `text` | `esphome.rf_code_received` | Home Assistant event name emitted by the RF receiver |
| `event` | `protocol` | `number` (`0`–`12`) | `4` | RF protocol number to match (`0` matches any protocol) |
| `helpers` | `light_state` | `entity` (`input_boolean` / `input_number`) | `""` | Helper tracking ceiling fan light state |
| `helpers` | `fan_state` | `entity` (`input_boolean`) | `""` | Helper tracking ceiling fan power state |
| `helpers` | `preset_mode` | `entity` (`input_select`) | `""` | Helper tracking fan speed preset (`"1"`–`"6"`) |
| `helpers` | `percentage` | `entity` (`input_number`) | `""` | Optional helper updated to `(n * 100 / 6) | int` on preset presses |
| `helpers` | `direction` | `entity` (`input_select`) | `""` | Helper tracking fan direction (`forward` / `reverse`) |
| `rf_codes` | `code_light` | `text` | `""` | RF code(s) for toggling the fan light |
| `rf_codes` | `code_fan` | `text` | `""` | RF code(s) for toggling fan power |
| `rf_codes` | `code_preset_1`–`code_preset_6` | `text` | `""` | RF code(s) for speed presets 1–6 |
| `rf_codes` | `code_direction` | `text` | `""` | RF code(s) for toggling fan direction |
| `echo_filter` | `ignore_entity` | `entity` (`script` / `automation`) | `""` | Script/automation whose recent `last_triggered` suppresses echo events |
| `echo_filter` | `ignore_seconds` | `number` (`0`–`30` s) | `0` | Window after `ignore_entity` triggers during which RF events are ignored |
| `controls` | `automation_override` | `entity` (`input_boolean`) | `[]` | When ON, ignores RF presses (unavailable/unknown counts as OFF) |
| `controls` | `blocking_entities` | `entity` (`input_boolean` / `binary_sensor`, `multiple: true`) | `[]` | When any is ON, ignores RF presses (unavailable/unknown counts as OFF) |
| `controls` | `extra_conditions` | `condition` | `[]` | Additional conditions checked before running a matched button action |

## Setup

1. Create the helper entities you want to update (`light_state`, `fan_state`, `preset_mode`, optional `percentage`, `direction`) from [`6_speed_fan_package_template.yaml`](./6_speed_fan_package_template.yaml) (or in the UI).
2. Capture the RF `protocol` and `code` values for each button on your remote via **Developer Tools → Events** (`esphome.rf_code_received`). Set `protocol` to `0` if your remote varies protocol numbers across captures.
3. Create an automation from `6 Speed Ceiling Fan Remote (1.2.0)` and populate the helper entities, button codes, and optional echo filter / controls.

## Known Limits

- Helper-tracked toggles (`light_state`, `fan_state`, `direction`) invert if a physical remote press is missed or doubled.
- Every listener using the same `ignore_entity` drops **all** presses during the `ignore_seconds` window, including genuine handheld presses for other fans. For toggle buttons (`light_state`, `fan_state`, `direction`), a dropped press leaves the helper inverted: later toggle presses flip both the device and the helper, so they stay out of step until the helper is corrected some other way (set manually, or by another source such as a lux automation for the light). Presets recover on the next preset press.
- Rapid presses of the same button within the RF receiver firmware's ~1.5 s window count as a single press.
- Runs in `mode: single` (`max_exceeded: silent`): an RF event arriving while a previous action is still running is dropped.
- A manual Run from the UI does nothing, because the actions only run for an `rf_code` trigger.

## Standards Notes

- **"Respect other automations" (`STANDARDS.md` §3):** Not applied. Each run mirrors a deliberate physical remote button press and has no target device state to preserve.
