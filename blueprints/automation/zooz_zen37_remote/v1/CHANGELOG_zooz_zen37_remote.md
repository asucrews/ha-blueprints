# CHANGELOG — Zooz ZEN37 Wall Remote

## v1.0.1 — 2026-12-10 — Minimum Home Assistant 2026.12.1 (#56)

- Minimum Home Assistant version raised to 2026.12.1 (`min_version`). No behaviour change.

## v1.0.0

Initial release.

- Maps Z-Wave JS Central Scene events (`zwave_js_value_notification`, `command_class: 91`) from a Zooz ZEN37 800LR 4-button remote (`ZEN37 800LR`, plus `ZEN37 LR` legacy filter) across Buttons 1–4 (`property_key` `"001"`–`"004"`, falling back to `property_key_name`).
- Provides collapsible per-button sections (`button_1`–`button_4`) with 28 optional action inputs (`button_<1..4>_x1`–`x5`, `button_<1..4>_held`, `button_<1..4>_released`, all defaulting to `[]`).
- Compares scene keys and press values inside single templates so Home Assistant variable re-parsing cannot turn `"001"` into `1`; unknown `property_key` or `value` payloads stop cleanly with a reason in the trace.
- Uses `mode: queued` (`max: 10`, `max_exceeded: silent`) so accepted presses run in order and excess presses or repeated `KeyHeldDown` events are dropped silently while full.
- Includes `Controls & Gating (optional)` (`automation_override`, `blocking_entities`, `extra_conditions`) using native fail-closed conditions (`match: any`, `state: ["on", unknown, unavailable]` inside `not`, `[]` passes, missing entities fail closed) evaluated in both `conditions:` and `actions:` so manual UI runs are gated and stop cleanly without running any button action.
