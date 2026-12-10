# Inovelli Smart Dimmer (VZW31-SN) v1

Scene-action automation blueprint for the Inovelli Smart Dimmer 2-1 Switch (`VZW31-SN`) over Z-Wave JS (`zwave_js_value_notification`). Supports main switch and aux switch up, down, and config buttons with single press, 2x–5x multi-tap, hold, and release actions, plus optional override, blocking-entity, and extra-condition gating. No helper entities or packages are required.

## Files

- `smart_dimmer.yaml` — automation blueprint (`v1.1.1`).
- `CHANGELOG_smart_dimmer.md` — version history.

## What the Blueprint Does

- **Trigger:** Listens for `zwave_js_value_notification` events matching `device_id` of `inovelli_switch` (`id: scene_event`). Runs in `mode: single` with `max_exceeded: silent` so overlapping presses while a sequence is running are dropped instead of queuing stale presses.
- **Variables:** Safely reads `trigger.id`, `trigger.event.data.property_key_name` (`001` down, `002` up, `003` config, `004` aux down, `005` aux up, `006` aux config), and `trigger.event.data.value` (`KeyPressed`, `KeyPressed2x`–`KeyPressed5x`, `KeyHeldDown`, `KeyReleased`), plus `has_value()`-guarded `override_ok` and `blockers_ok` booleans.
- **Conditions & Controls:** Requires `trigger_id == 'scene_event'` (when top-level conditions are evaluated, e.g. `automation.trigger` with `skip_condition: false`), then applies controls in priority order: `automation_override` ON, any `blocking_entities` ON (both skip the run; unavailable/unknown counts as OFF), and `extra_conditions`.
- **Actions:** Branches on `trigger.id` (`scene_event`), then nested `choose` blocks route the button (`up`, `down`, `config`, `aux_up`, `aux_down`, `aux_config`) and press type (`1x`–`5x`, `hold`, `release`) to the matching action sequence input (42 total optional action inputs, all defaulting to `[]`). A manual Run from the UI does nothing, because Home Assistant skips top-level conditions on a manual Run and the actions only run for a `scene_event` trigger.

## Device Setup Note

The `x2`, `x3`, `x4`, and `x5` multi-tap scene actions do **not** fire if the switch is configured in **Instant On** mode. Disable Instant On on the VZW31-SN if you want multi-tap scenes.

## Key Inputs

| Input Group | Inputs | Type | Default | Purpose |
|---|---|---|---|---|
| `required_entities` | `inovelli_switch` | `device` (`zwave_js`, Inovelli `VZW31-SN`) | required | Target Z-Wave JS switch device |
| `up_actions` | `up_action`, `up_x2_action`–`up_x5_action`, `up_hold_action`, `up_release_action` | `action` | `[]` | Actions for main paddle up button |
| `down_actions` | `down_action`, `down_x2_action`–`down_x5_action`, `down_hold_action`, `down_release_action` | `action` | `[]` | Actions for main paddle down button |
| `config_actions` | `config_action`, `config_x2_action`–`config_x5_action`, `config_hold_action`, `config_release_action` | `action` | `[]` | Actions for main config button |
| `aux_up_actions` | `aux_up_action`, `aux_up_x2_action`–`aux_up_x5_action`, `aux_up_hold_action`, `aux_up_release_action` | `action` | `[]` | Actions for aux paddle up button |
| `aux_down_actions` | `aux_down_action`, `aux_down_x2_action`–`aux_down_x5_action`, `aux_down_hold_action`, `aux_down_release_action` | `action` | `[]` | Actions for aux paddle down button |
| `aux_config_action` | `aux_config_action`, `aux_config_x2_action`–`aux_config_x5_action`, `aux_config_hold_action`, `aux_config_release_action` | `action` | `[]` | Actions for aux config button |
| `controls` | `automation_override`, `blocking_entities`, `extra_conditions` | `input_boolean`, `input_boolean`/`binary_sensor` (`multiple`), `condition` | `[]` | Optional override, blocking entities, and extra conditions |

## Setup

1. Ensure the Inovelli VZW31-SN is paired via Z-Wave JS (and disable Instant On mode if using `x2`–`x5` multi-taps).
2. Create an automation from `Inovelli Smart Dimmer FKA 2-1 Switch - VZW31-SN - ZWave-JS (1.1.1)` in the Home Assistant UI (or YAML).
3. Select `inovelli_switch` and configure any desired button action sequences.
4. Optionally configure `automation_override`, `blocking_entities`, or `extra_conditions` under **Controls & Gating (optional)**.

## Standards Notes

- **"Respect other automations" (`STANDARDS.md` §3):** Not applied. Each run handles a deliberate button press and routes to a user-defined action, so the blueprint has no target device state to preserve.
