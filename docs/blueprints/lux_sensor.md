# LUX Sensor Stable

Implementation documentation for `lux_sensor.yaml` (`v1.2.1`).

## Source

- Blueprint: `blueprints/automation/lux_sensor/v1/lux_sensor.yaml`
- Package template: `blueprints/automation/lux_sensor/v1/lux_sensor_package_template.yaml`
- Blueprint README: `blueprints/automation/lux_sensor/v1/README_lux_sensor_v1.md`
- Changelog: `blueprints/automation/lux_sensor/v1/CHANGELOG_lux_sensor.md`
- Example: `examples/lux_sensor/living_room_automation.yaml`

## Scope

Evaluates a room illuminance (`lux`) sensor against separate day and night hysteresis thresholds (with optional blind/curtain cover overrides, optional delay/hold timing, and optional gating controls) and writes `0` or `100` to an `input_number` helper.

- **Does:** Set `light_input_number` to `100` when lux rises above the active `above` threshold or `0` when lux drops below the active `below` threshold (skipping redundant writes when already equal), using night thresholds when `night_entity` is `'on'` or an optional cover is `'closed'`.
- **Does not:** Control lights directly, trigger re-evaluation on cover/night changes alone (the next lux reading, startup/reload, or gating release evaluates them), or compute lux deltas between indoor/outdoor sensors (see `lux_sensor_sync` for delta-based inference).

## Min HA Version

`2026.12.1`

## Inputs

| Input Group | Input | Type | Default | Purpose |
|---|---|---|---|---|
| `lux_sensor` | `lux_sensor` | `entity` (`sensor`) | required | Illuminance sensor triggering evaluation |
| `lux_sensor` | `light_input_number` | `entity` (`input_number`) | required | Target helper set to `0` or `100` |
| `lux_sensor` | `night_entity` | `entity` | `binary_sensor.night` | Optional entity whose `'on'` state selects night thresholds (conventional name, not required) |
| `light_levels` | `day_above_lux_level` | `number` (`0`–`250` lx) | `0` | Day threshold above which helper becomes `100` |
| `light_levels` | `day_below_lux_level` | `number` (`0`–`250` lx) | `0` | Day threshold below which helper becomes `0` |
| `light_levels` | `night_above_lux_level` | `number` (`0`–`250` lx) | `0` | Night threshold above which helper becomes `100` |
| `light_levels` | `night_below_lux_level` | `number` (`0`–`250` lx) | `0` | Night threshold below which helper becomes `0` |
| `window_blinds_or_curtains` | `cover_blind` | `entity` (`cover`) | `''` | Optional blind cover; `'closed'` selects night thresholds |
| `window_blinds_or_curtains` | `cover_curtain` | `entity` (`cover`) | `''` | Optional curtain cover; `'closed'` selects night thresholds |
| `timing` | `lux_sensor_delay` | `number` (`0`–`10` s) | `0` | Optional delay before reading current lux and evaluating |
| `timing` | `hold_seconds` | `number` (`0`–`600` s) | `0` | Optional hold duration target must stay unchanged before writing |
| `controls` | `automation_override` | `entity` (`input_boolean`) | `[]` | When ON, skips evaluation and helper writes (unavailable/unknown counts as OFF) |
| `controls` | `blocking_entities` | `entity` (`input_boolean` / `binary_sensor`, `multiple: true`) | `[]` | When any is ON, skips helper writes (unavailable/unknown counts as OFF) |
| `controls` | `extra_conditions` | `condition` | `[]` | Additional conditions checked on triggers, after delay, and after hold |

## Behavior

- **Mode:** `single` with `max_exceeded: silent` (drops readings arriving during a delay or hold because the active run re-reads current lux when the wait finishes; during a hold, target changes re-loop up to 20 passes so threshold crossings are not dropped).
- **Triggers:**
  - `lux_change`: state trigger on `!input lux_sensor` with no `to:` or `not_to:`, so both state transitions and attribute-only updates trigger evaluation.
  - `ha_start`: `homeassistant` `start` event.
  - `reloaded`: `automation_reloaded` event.
  - `override_off` / `blocker_off`: state triggers `to: "off"` (enabled when configured).
- **Conditions:** Checks `override_ok`, `blockers_ok` (both `has_value()`-guarded so `unavailable`/`unknown` counts as OFF), and `extra_conditions`.
- **Actions:**
  1. Re-checks override and blocking entities, then validates `lux_sensor` (`has_value()`, `is_number()`, `| float`, finite check) into `lux_ok`; stops with a reason before any delay if controls block writing or `lux_sensor` is unavailable, unknown, non-numeric, or non-finite.
  2. Branches on `trigger_id` with `choose`: `lux_change` runs `lux_sensor_delay` (when `> 0`) so a fresh reading settles; reconcile paths (`ha_start`, `reloaded`, `override_off`, `blocker_off`, and manual runs) take the `default` branch and skip the delay. All paths share the remaining evaluate/hold/write sequence.
  3. Evaluates current `lux_sensor`, `night_entity`, covers, and `light_input_number` directly from raw states inside each template (`has_value()`, `is_number()`, `| float`, and finite check, carrying only `target` and boolean flags across steps); selects night thresholds when `night_entity` is `'on'` or either cover is `'closed'`, else day thresholds.
  4. Re-checks override, blocking entities, and `extra_conditions` (via `if` + `stop`, so manual runs and post-delay runs stay gated), then stops with a reason if `lux_sensor` or `light_input_number` is non-numeric / non-finite / unavailable / unknown, `target` is `none`, or the helper's numeric state already equals `target`.
  5. If `hold_seconds > 0`, runs a `repeat` loop (up to 20 passes) while a write is needed (`target` is not `none`, helper is numeric and finite, and helper differs from `target`). Each pass waits via `wait_template` until the recomputed target changes, with timeout `hold_seconds` and `continue_on_timeout: true`. On target change, recomputes and loops again with the new target (ending the loop if the new target is `none`, the helper becomes non-numeric or non-finite, or it already equals the helper). On timeout, recomputes from current states and re-checks override, blocking entities, numeric finite helper state, and `extra_conditions` (via `if` + `stop` so a false condition ends the run cleanly); writes if `target` still matches and differs from the helper, then ends the loop. If `hold_seconds == 0`, skips the loop and wait and writes immediately.

## Setup Order

1. Create an `input_number` helper (for example `input_number.<room_slug>_light_level`, range `0`–`100`, step `1`) using [`blueprints/automation/lux_sensor/v1/lux_sensor_package_template.yaml`](../../blueprints/automation/lux_sensor/v1/lux_sensor_package_template.yaml) (or create a Number helper in the UI).
2. Install `blueprints/automation/lux_sensor/v1/lux_sensor.yaml`.
3. Create an automation from `LUX Sensor Stable (1.2.1)` and bind `lux_sensor`, `light_input_number`, `night_entity` (defaults to conventional `binary_sensor.night`), optional covers, and day/night thresholds.
4. Optionally configure **Timing (optional)** (`lux_sensor_delay`, `hold_seconds`) and **Controls & Gating (optional)** (`automation_override`, `blocking_entities`, `extra_conditions`).
