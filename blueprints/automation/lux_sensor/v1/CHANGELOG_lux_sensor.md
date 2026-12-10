# CHANGELOG — LUX Sensor Stable

## v1.2.1 — 2026-12-10 — Minimum Home Assistant 2026.12.1 (#56)

- Minimum Home Assistant version raised to 2026.12.1 (`min_version`). No behaviour change.

## v1.2.0

Brought up to `STANDARDS.md` and added an optional hold duration before writing.

- **Header & docs (Section 1):** Bumped to `1.2.0`, removed HTML `<br/>`, and structured the description into `HOW IT WORKS`, `CONTROLS (priority order)`, and `KNOWN LIMITS (v1.2.0)`.
- **Inputs, timing & controls (Sections 2–3):** Added section `icon` fields, fixed the `lux_sensor_delay` display name (`Delay before acting (optional)`), renamed section key `window_blinds_or_curtians` to `window_blinds_or_curtains` (all instance input keys, selectors, and defaults unchanged), documented `night_entity` (`binary_sensor.night` default) as a conventional name rather than a requirement, added `hold_seconds` (`0`–`600` s, default `0`) in a new collapsed `Timing (optional)` section alongside `lux_sensor_delay`, and added the collapsed `Controls & Gating (optional)` section (`automation_override`, `blocking_entities`, `extra_conditions`).
- **Gating & priority order:** `automation_override` ON skips evaluation and writes; any `blocking_entities` ON skips writes; `extra_conditions` must pass before evaluating (checked on triggers, re-checked after any delay alongside override/blockers, and re-checked again before writing after a hold via `if` + `stop` so a failed condition exits the `repeat` loop cleanly). Override or blocker states of `unavailable`/`unknown` count as OFF, and turning OFF triggers a reconciliation run.
- **Syntax, concurrency & robustness (Sections 4–6):** Migrated to `triggers:`/`conditions:`/`actions:` with trigger IDs (`lux_change` without `to:` or `not_to:` so attribute-only updates continue to trigger evaluation, `ha_start`, `reloaded` on `automation_reloaded`, `override_off`, `blocker_off`), branched via `choose` on guarded `trigger_id` (`lux_change` applies `lux_sensor_delay` before re-reading, while reconcile paths and manual runs skip the delay, all sharing one evaluate/hold/write sequence), kept `mode: single` with `max_exceeded: silent` and documented why, guarded `trigger_id` so manual UI runs evaluate safely without error, and guarded lux/helper/night/cover reads with `has_value()` and `| float(none)`.
- **Package template (Section 7):** Added [`lux_sensor_package_template.yaml`](./lux_sensor_package_template.yaml) defining a generic `0`–`100` (step `1`) `input_number` helper.
- **Deliberate behaviour improvements:**
  - **Re-read after delay & reconcile fast-path:** On `lux_change`, when `lux_sensor_delay > 0`, current `lux_sensor`, `night_entity`, cover states, `light_input_number`, override/blockers, and `extra_conditions` are re-checked after the delay instead of acting on the pre-delay trigger value; reconcile paths (`ha_start`, `reloaded`, `override_off`, `blocker_off`, and manual runs) skip the delay.
  - **Non-numeric / unavailable lux or helper:** Stops cleanly with a reason before the delay when `lux_sensor` is non-numeric / unavailable / unknown, and stops with a reason (no write, no error) whenever `lux_sensor` or `light_input_number` is non-numeric / unavailable / unknown before a hold or write instead of raising a `| float` template error or writing to an unavailable helper.
  - **Write skip:** Skips `input_number.set_value` when the helper's current numeric value already equals the computed target (`0` or `100`).
  - **Optional hold (`hold_seconds > 0`):** Uses a `repeat` loop (up to 20 passes) while a write is needed (`target` is set and differs from the helper's numeric state), waiting via `wait_template` for the recomputed target to change (timeout `hold_seconds`, `continue_on_timeout: true`). On target change, recomputes and loops with the new target (ending if `none`, helper becomes non-numeric, or equal to the helper) so crossings during a hold are not dropped under `mode: single`; on timeout, recomputes and writes if still needed, helper is still numeric, and override/blockers/`extra_conditions` still allow writing, then ends. `hold_seconds: 0` skips the loop and wait completely.

## v1.1.0

Promoted from legacy and parameterized the night-mode entity.

- Promoted `lux_sensor.yaml` from legacy into `blueprints/automation/lux_sensor/v1/` with updated `source_url`, `author: asucrews`, and `Version: 1.1.0` description line.
- Added `night_entity` input (`entity` selector, default `binary_sensor.night`) replacing the hard-coded `binary_sensor.night` state condition.
- Preserved all trigger, delay, cover-state, threshold comparison, `input_number.set_value` (`0` / `100`), and `mode: single` behavior.
