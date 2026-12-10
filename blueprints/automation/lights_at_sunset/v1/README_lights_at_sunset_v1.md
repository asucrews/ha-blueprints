# Lights Based on Sun (Offset Restore) v1

Automation blueprint (`v1.2.1`) for sun-offset exterior lighting with optional
fixed daily turn-on time, night-phase manual-off restore, restart/reload
reconciliation, configurable brightness/kelvin levels, and optional
override/blocker/condition gating. No helper entities or companion package
template are required beyond a sun phase `sensor` entity whose state reports
`"night"`.

## Files

- `lights_at_sunset.yaml` — automation blueprint (`v1.2.1`).
- `CHANGELOG_lights_at_sunset.md` — version history.

## What the Blueprint Does

- **Triggers (`mode: single`, `max_exceeded: silent`):**
  1. `sunset_offset`: `sun` sunset with `sunset_offset` (default `-00:45:00`).
  2. `sunrise_offset`: `sun` sunrise with `sunrise_offset` (default `00:45:00`).
  3. `front_door_manual_off`: any entity in `front_lights` transitions to `"off"` with `not_from: [unavailable, unknown]`.
  4. `garage_door_manual_off`: any entity in `garage_lights` transitions to `"off"` with `not_from: [unavailable, unknown]`.
  5. `now`: `template` trigger (enabled when `fixed_on_time` is non-empty) matching `now().hour` and `now().minute` against `today_at(fixed_on_time)` (seconds ignored; evaluates to `false` when empty).
  6. `ha_start`: Home Assistant `start` event to reconcile light groups during `"night"` (checks `sun_phase_sensor` at start time only).
  7. `reloaded`: `automation_reloaded` event to reconcile light groups during `"night"` (checks `sun_phase_sensor` at reload time only).
  8. `override_off` / `blocker_off`: state triggers (`from: "on"`, `to: "off"`, enabled only when configured) to reconcile light groups during `"night"` when gating clears (`unavailable`/`unknown` → `"off"` and initial `None` → `"off"` do not trigger; if an active control goes `on` → `unavailable` → `off`, the block releases without a reconcile until the next scheduled or manual event).
- **Controls (priority order):**
  1. `automation_override` ON → skips all actions; when turned OFF (`on` → `off`), reconciles during `"night"`.
  2. `blocking_entities` (any ON) → skips all actions; when the last one turns OFF (`on` → `off`), reconciles during `"night"`.
  3. `extra_conditions` → evaluated once in `actions:` before acting; stops with a reason on failure.
  Unavailable or unknown override/blocker states count as OFF (evaluated via positive-match native `condition: state` with `match: any` and `state: "on"` inside `not` in both `conditions:` and `actions:`, which also passes `[]` defaults, supports valid entity registry UUIDs, and fails closed at runtime if a valid configured entity ID has no current state; a deleted or unresolvable registry UUID fails automation validation at load/reload so the automation will not load until you reselect or clear the stale input).
- **Actions (`choose` on guarded `trigger_id`):**
  - On `sunset_offset` or `now`: turns on `front_lights`, optional `string_lights`, and `garage_lights` at `brightness_pct` (default `100`) and `color_temp_kelvin` (default `6500`).
  - On `sunrise_offset`: turns off `front_lights`, optional `string_lights`, and `garage_lights`.
  - On `front_door_manual_off`: requires `trigger.from_state` (`None → off` on initial publication stops with a reason) and checks `sun_phase_sensor` via a dedicated `unavailable`/`unknown` stop branch followed by a positive `state: "night"` `if`/`else` guard (stopping if it has no current state or is not `"night"`); when `"night"`, turns `front_lights` and optional `string_lights` back on (`brightness_pct`, `color_temp_kelvin`).
  - On `garage_door_manual_off`: requires `trigger.from_state` (`None → off` on initial publication stops with a reason) and checks `sun_phase_sensor` via a dedicated `unavailable`/`unknown` stop branch followed by a positive `state: "night"` `if`/`else` guard (stopping if it has no current state or is not `"night"`); when `"night"`, turns `garage_lights` back on (`brightness_pct`, `color_temp_kelvin`).
  - On `ha_start`, `reloaded`, `override_off`, `blocker_off`, or `manual` (UI Run): checks `sun_phase_sensor` at that moment only (a start or reload during twilight is not caught up later) via a dedicated `unavailable`/`unknown` stop branch followed by a positive `state: "night"` `if`/`else` guard (stopping if it has no current state or is not `"night"`); when `"night"`, checks each non-empty light group (`front_lights`, `string_lights`, `garage_lights`) with a native `condition: state` (`match: any`, `state: "off"`) and calls `light.turn_on` on that whole group (`brightness_pct`, `color_temp_kelvin`) whenever at least one light in the group is `"off"`. Never turns lights off on start, reload, or gating release.

## Key Inputs

| Input Group | Input | Type | Default | Purpose |
|---|---|---|---|---|
| `lights` | `front_lights` | `entity` (`light`, multiple) | required | Primary light group turned on/off and restored with `string_lights` |
| `lights` | `garage_lights` | `entity` (`light`, multiple) | required | Secondary light group turned on/off and restored independently |
| `lights` | `string_lights` | `entity` (`light`, multiple) | `[]` | Optional accent lights controlled alongside `front_lights` |
| `lights` | `sun_phase_sensor` | `entity` (`sensor`) | required | Sensor whose `"night"` state enables manual-off restore and reconcile |
| `timing` | `sunset_offset` | `duration` (`allow_negative: true`) | `{hours: 0, minutes: -45, seconds: 0}` | Offset relative to sunset |
| `timing` | `sunrise_offset` | `duration` (`allow_negative: true`) | `{hours: 0, minutes: 45, seconds: 0}` | Offset relative to sunrise |
| `timing` | `fixed_on_time` | `time` | `""` (disabled) | Optional daily time to also turn all lights on (minute precision) |
| `light_settings` | `brightness_pct` | `number` (`1`–`100` %) | `100` | Brightness percentage when turning lights on or restoring |
| `light_settings` | `color_temp_kelvin` | `color_temp` (`2000`–`6500` K) | `6500` | Colour temperature in Kelvin when turning lights on or restoring |
| `controls` | `automation_override` | `entity` (`input_boolean`) | `[]` | When ON, skips all actions (unavailable/unknown counts as OFF) |
| `controls` | `blocking_entities` | `entity` (`input_boolean` / `binary_sensor`, multiple) | `[]` | When any is ON, skips all actions (unavailable/unknown counts as OFF) |
| `controls` | `extra_conditions` | `condition` | `[]` | Additional conditions evaluated once before acting |

## Setup

1. Ensure you have a sun phase `sensor` entity that reports `"night"` during nighttime hours (no package template or extra helper entities are needed).
2. Create an automation from `Lights Based on Sun (Offset Restore) (1.2.1)` in the Home Assistant UI (or YAML).
3. Bind `front_lights`, `garage_lights`, optional `string_lights`, and `sun_phase_sensor`.
4. Optionally adjust `sunset_offset`, `sunrise_offset`, `fixed_on_time`, **Light settings (optional)** (`brightness_pct`, `color_temp_kelvin`), and **Controls & Gating (optional)** (`automation_override`, `blocking_entities`, `extra_conditions`).

## Standards Notes

- **"Respect other automations" (`STANDARDS.md` §3):** Not applied. Restoring lights a person or another source turned off during the night phase is the blueprint's explicit purpose.
- **Scheduled and restore re-send behaviour (`STANDARDS.md` §6):** The scheduled (`sunset_offset`, `now`) and manual-off restore (`front_door_manual_off`, `garage_door_manual_off`) paths intentionally re-send `brightness_pct` and `color_temp_kelvin`, matching `1.1.0`, and `sunrise_offset` issues an unconditional `light.turn_off` to all configured groups.
- **Group-level recovery and mixed-group re-send (`STANDARDS.md` §6):** Restart, reload, and gating-release recovery checks `sun_phase_sensor` at that moment only (a start or reload during twilight is not caught up later) and evaluates each non-empty group (`front_lights`, `string_lights`, `garage_lights`) with a native `condition: state` (`match: any`, `state: "off"`). If any light in a group is `"off"`, `light.turn_on` is called for that whole group, which re-sends `brightness_pct` and `color_temp_kelvin` to lights in that group that are already `"on"`.
- **Companion package template (`STANDARDS.md` §7):** None needed; this blueprint does not require any helper entities.
- **Minimum Home Assistant version (`2026.12.1`):** The release the author runs and tests on. The features used need at least `2024.10.0` (`max(2024.10.0, 2024.7.0)`): plural `triggers:`/`conditions:`/`actions:` and `- trigger:` syntax (`2024.10.0`), `duration` selector `allow_negative` (`2024.7.0`, `home-assistant/core#116134`), templated `enabled:` and collapsible sections (`2024.6.0`), plus `match: any`, `stop`, and `not_from` (`2022.5`).
