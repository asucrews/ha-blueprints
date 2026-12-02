# WITB Lights OFF Hook (VZW31-SN)

## Scope

- Source blueprint: `blueprints/script/witb_switch_light_profiles/v1/witb_lights_off_hook_vzw31sn.yaml`
- Previous filename: `blueprints/script/witb_switch_light_profiles/v1/final_updated_witb_hook_off_vzw31sn_no_value_source_cleaned_final.yaml`
- Blueprint name: `WITB Lights OFF Hook (Profile: VZW31-SN Switch + Bulb) v2.3.0`
- Domain: `script`
- Home Assistant minimum: `2025.4.0` (v2.3.0+ relies on 2025.4 variable scoping for `_had_wait`, where a `variables:` action inside a nested block updates the outer variable; users on older Home Assistant versions should stay on `v2.2.0`)

This script blueprint is an OFF hook profile for WITB actions in setups where smart bulbs are behind an Inovelli VZW31-SN dimmer.

## Primary Behavior

- Accepts optional call `fields:` (`lights`, `transition`, `reason`, `occupancy_entity`); each passed field overrides the corresponding blueprint input, and omitted fields use the configured inputs unchanged.
- Turns off currently available bulbs immediately.
- If bulbs are unavailable/unknown, can recover by toggling Smart Bulb Mode (`0 -> 1`) and retrying.
- Can run Z-Wave ping attempts before config writes.
- Uses recheck loop to enforce OFF as bulbs reconnect.
- When `occupancy_entity` is passed, checks that its state is not `'on'` before bulb `light.turn_off` commands (the first `light.turn_off` on available bulbs, verify retries, and the recheck loop unconditionally; post-reset `light.turn_off` after a wait/delay) and before delayed forced switch `turn_on` commands (while letting any in-progress Smart Bulb Mode parameter writes finish and recording reset bookkeeping first so Smart Bulb Mode stays enabled), skipping the command and stopping the script if the room became occupied again.
- Can emit persistent and/or notify-service diagnostics.

## Script Fields (v2.2.0+, `occupancy_entity` in v2.3.0+)

All fields are optional (`required: false`). Passed values override the configured blueprint inputs; omitted fields leave configured input behavior unchanged:

- `lights` (`entity` selector, domain `light`, `multiple: true`): a non-empty list wins over the configured `lights` input; an empty list (`[]`), `none`, or `''` counts as not supplied, so the hook uses its configured `lights`.
- `transition` (`number`, seconds): replaces the configured `transition` input (including `0`).
- `reason` (`text`): caller context string included in unavailable-bulb power notifications.
- `occupancy_entity` (`entity` selector, domains `binary_sensor` and `input_boolean`, v2.3.0+): when set, bulb `light.turn_off` commands (the first `light.turn_off` on available bulbs, verify retries, and the recheck loop unconditionally; post-reset `light.turn_off` after a wait/delay) and delayed forced switch `turn_on` commands (after a wait/delay) are skipped and the script stops if this entity's state is `'on'`. (Guarding the first `light.turn_off` unconditionally prevents a stale OFF from acting after re-entry while the default SBM path waits on `zwave_js.set_config_parameter`; calls that omit `occupancy_entity`, such as standalone or dimmer calls, are unchanged.) An in-progress SBM parameter toggle (`0 -> 1`) finishes its parameter writes and reset bookkeeping before guarding subsequent light commands.

## Inputs

### Core / Fallback Payload Inputs

- `lights` (optional, default `[]`): fallback light entity IDs used when the `lights` field is not supplied (`[]`, `none`, `''`, or omitted).
- `transition` (optional, default `0`): fallback transition seconds used when `transition` field is not passed.

### Device/Recovery

- `vzw31_entity` (required)
- optional: `vzw31_node_status`, `vzw31_ping_button`
- ping controls: `ping_attempts`, `ping_timeout_s`, `ping_retry_delay_s`
- timing: `power_on_delay_ms`, `availability_timeout_s`, `settle_after_rejoin_ms`
- recheck: `recheck_enabled`, `recheck_interval_s`, `recheck_attempts`, `recheck_only_if_any_missing`
- recovery toggles: `reset_power_if_unavailable`, `ensure_smart_bulb_mode_enabled`

### Notifications

- `notify_enabled`
- `notify_mode` (`persistent`, `notify`, `both`)
- `notify_service`
- `notify_prefix`

### Smart Bulb Mode Advanced

- `smart_bulb_mode_param` (default: `52`)
- `smart_bulb_mode_disabled_value` (default: `0`)
- `smart_bulb_mode_enabled_value` (default: `1`)
- `sbm_toggle_delay_ms` (default: `300`)

## Integration Notes

1. Create a script instance from this blueprint for each room profile.
2. Set room-specific VZW31 entity, recovery settings, and fallback `lights` / `transition` inputs (so the script also works stand-alone).
3. Call the script from your action hook with optional override fields (`lights`, `transition`, `reason`, `occupancy_entity`), or with no fields to use the configured inputs.
