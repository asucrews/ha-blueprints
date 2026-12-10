# CHANGELOG — Inovelli Smart Dimmer (VZW31-SN)

## v1.1.1 — 2026-12-10 — Minimum Home Assistant 2026.12.1 (#56)

- Minimum Home Assistant version raised to 2026.12.1 (`min_version`). No behaviour change.

## v1.1.0

Brought up to `STANDARDS.md` with unchanged button-mapping behaviour for existing setups.

- **Header & docs (Section 1):** Bumped to `1.1.0`, fixed the `Inovelli Inovelli` typo, removed HTML `<br/>`, and structured the description into `HOW IT WORKS`, `CONTROLS (priority order)`, and `KNOWN LIMITS (v1.1.0)`.
- **Inputs & controls (Sections 2–3):** Added section `icon` fields, `(optional)` suffixes and `Leave empty to do nothing.` descriptions on the 42 action inputs, renamed section key `aux_down_actons` to `aux_down_actions` (all input keys unchanged), and added the collapsed `Controls & Gating (optional)` section (`automation_override`, `blocking_entities`, `extra_conditions`).
- **Gating & priority order:** Override ON or any blocking entity ON skips the run (a button mapper has no state or bookkeeping to reconcile), followed by `extra_conditions`. Evaluated with `has_value()`-safe templates so `unavailable` / `unknown` override or blocker states count as OFF.
- **Syntax, concurrency & robustness (Sections 4–6):** Documented why `mode: single` (`max_exceeded: silent`) is used, migrated to `triggers:` / `- trigger: event` (`id: scene_event`) / `conditions:` / `actions:` with `choose` branching on `trigger.id`, and guarded `trigger_id`, `button`, and `action_type` variables so manual UI runs render safely; a manual Run does nothing, because Home Assistant skips top-level conditions on a manual Run and the actions only run for a `scene_event` trigger.

## v1.0.0

1.0.0 promoted from legacy, no behaviour change.

- Promoted `smart_dimmer.yaml` from legacy into the active `blueprints/automation/smart_dimmer/v1/` structure with updated `source_url`, `author: asucrews`, and `Version: 1.0.0` description line.
- Listens for `zwave_js_value_notification` events on an Inovelli `VZW31-SN` device (`mode: single`, `max_exceeded: silent`).
- Routes main and aux switch buttons (`001`–`006`: down, up, config, aux down, aux up, aux config) across `KeyPressed`, `KeyPressed2x`–`KeyPressed5x`, `KeyHeldDown`, and `KeyReleased` events to 42 configurable action inputs.
