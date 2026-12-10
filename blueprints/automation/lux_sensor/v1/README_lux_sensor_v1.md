# LUX Sensor Stable v1

Automation blueprint (`v1.2.1`) that drives a `0` / `100` `input_number` light-permission helper from a room illuminance (`lux`) sensor using configurable day and night thresholds, optional blind/curtain cover checks, optional delay and hold timers, and optional override/blocker/condition gating.

## Files

- `lux_sensor.yaml` — automation blueprint (`v1.2.1`).
- `lux_sensor_package_template.yaml` — companion `input_number` helper package template (`0`–`100`, step `1`).
- `CHANGELOG_lux_sensor.md` — version history.

## What the Blueprint Does

- **Triggers (`mode: single`, `max_exceeded: silent`):**
  - `lux_change`: State trigger on `lux_sensor` with no `to:` or `not_to:` so both state changes and attribute-only updates trigger evaluation.
  - `ha_start`: Home Assistant `start` event to re-evaluate after a restart drops a pending delay or hold.
  - `reloaded`: `automation_reloaded` event to re-evaluate after an automation reload drops a pending delay or hold.
  - `override_off` / `blocker_off`: State triggers (`to: "off"`, enabled only when configured) to reconcile when gating clears.
  - Actions stop before any delay when override/blockers are active or when `lux_sensor` is `unavailable`, `unknown`, or non-numeric.
  - Remaining actions branch on the guarded `trigger_id` via `choose`: `lux_change` applies `lux_sensor_delay` (when `> 0`) before re-reading current states, while reconcile paths (`ha_start`, `reloaded`, `override_off`, `blocker_off`, and manual UI runs) skip the delay. All paths share one evaluate/hold/write sequence after the `choose`.
- **Controls (priority order):**
  1. `automation_override` ON → skips evaluation and helper writes.
  2. `blocking_entities` (any ON) → skips helper writes.
  3. `extra_conditions` → checked in top-level `conditions:` before running on triggers, re-checked in `actions:` after any delay (and on manual runs) alongside override/blockers, and re-checked again before writing after a hold.
  Unavailable or unknown override/blocker states count as OFF.
- **Optional Delay & Evaluation:**
  - On `lux_change`, if `lux_sensor_delay | float(0) > 0`, delays `lux_sensor_delay` seconds, then re-checks override, blocking entities, and `extra_conditions` and reads current `lux_sensor`, `night_entity`, cover states, and `light_input_number`. Reconcile paths (`ha_start`, `reloaded`, `override_off`, `blocker_off`, manual) skip the delay and evaluate immediately.
  - Uses **night** thresholds (`night_above_lux_level`, `night_below_lux_level`) when `night_entity` is `'on'`, or when either `cover_blind` or `cover_curtain` is `'closed'`; otherwise uses **day** thresholds (`day_above_lux_level`, `day_below_lux_level`).
  - Computes `target`: `100` when `lux > above`, `0` when `lux < below`, or `none` inside the band or when lux is non-numeric / `unavailable` / `unknown`.
  - Requires `light_input_number` to have a numeric state before entering a hold and before every write; if `lux_sensor` or `light_input_number` is `unavailable`, `unknown`, or non-numeric, stops with a reason and makes no write.
  - Skips writing when `target` is `none` or the helper's current numeric state already equals `target`.
- **Optional Hold (`hold_seconds > 0`):**
  - When `target` is set, the helper has a numeric state differing from `target`, and `hold_seconds > 0`, enters a `repeat` loop (up to 20 passes) while a write is needed (`target` is not `none` and the helper's numeric state differs from `target`).
  - Each pass waits via `wait_template` for the recomputed target to change, with `timeout: hold_seconds` and `continue_on_timeout: true`.
  - On timeout, recomputes from current states and re-checks override, blocking entities, numeric helper state, and `extra_conditions` (via `if` + `stop` so a failed condition terminates the run and exits the `repeat` cleanly), writes if `target` still matches and differs from the helper, then ends the loop.
  - On target change, recomputes and loops again with the new target (ending the loop if the new target is `none`, the helper becomes non-numeric, or it already equals the helper) so threshold crossings during a hold are not dropped under `mode: single`.
  - When `hold_seconds == 0`, skips the loop and wait and writes immediately.

## Key Inputs

| Input Group | Input | Type | Default | Purpose |
|---|---|---|---|---|
| `lux_sensor` | `lux_sensor` | `entity` (`sensor`) | required | Illuminance sensor to monitor |
| `lux_sensor` | `light_input_number` | `entity` (`input_number`) | required | Target helper set to `0` or `100` |
| `lux_sensor` | `night_entity` | `entity` | `binary_sensor.night` | Optional entity whose `'on'` state selects night thresholds (conventional name, not required) |
| `light_levels` | `day_above_lux_level` | `number` (`0`–`250` lx) | `0` | Day threshold above which `light_input_number` becomes `100` |
| `light_levels` | `day_below_lux_level` | `number` (`0`–`250` lx) | `0` | Day threshold below which `light_input_number` becomes `0` |
| `light_levels` | `night_above_lux_level` | `number` (`0`–`250` lx) | `0` | Night threshold above which `light_input_number` becomes `100` |
| `light_levels` | `night_below_lux_level` | `number` (`0`–`250` lx) | `0` | Night threshold below which `light_input_number` becomes `0` |
| `window_blinds_or_curtains` | `cover_blind` | `entity` (`cover`) | `''` | Optional blind cover; `'closed'` selects night thresholds |
| `window_blinds_or_curtains` | `cover_curtain` | `entity` (`cover`) | `''` | Optional curtain cover; `'closed'` selects night thresholds |
| `timing` | `lux_sensor_delay` | `number` (`0`–`10` s) | `0` | Optional delay before reading current lux and evaluating thresholds |
| `timing` | `hold_seconds` | `number` (`0`–`600` s) | `0` | Optional hold duration the target must remain unchanged before writing |
| `controls` | `automation_override` | `entity` (`input_boolean`) | `[]` | Optional override; when ON, skips evaluation and writes |
| `controls` | `blocking_entities` | `entity` (`input_boolean` / `binary_sensor`, `multiple: true`) | `[]` | Optional blockers; when any is ON, skips writes |
| `controls` | `extra_conditions` | `condition` | `[]` | Optional additional conditions checked on triggers, after delay, and after hold |

## Setup

1. Create an `input_number` helper (range `0`–`100`, step `1`) from [`lux_sensor_package_template.yaml`](./lux_sensor_package_template.yaml) (or in the UI) to hold the calculated light level output, and point `night_entity` at your night indicator (defaults to the conventional name `binary_sensor.night`, or leave/replace with any entity).
2. Create an automation from `LUX Sensor Stable (1.2.1)` in the Home Assistant UI (or YAML).
3. Bind `lux_sensor`, `light_input_number`, optional `night_entity` / `cover_blind` / `cover_curtain`, and set day/night lux thresholds.
4. Optionally configure `lux_sensor_delay` or `hold_seconds` under **Timing (optional)** and `automation_override`, `blocking_entities`, or `extra_conditions` under **Controls & Gating (optional)**.

## Standards Notes

- **"Respect other automations" (`STANDARDS.md` §3):** Not applied. The lux reading is the authority for the inferred light level by design; any manual or RF change to the helper is corrected on the next reading that crosses a threshold.
