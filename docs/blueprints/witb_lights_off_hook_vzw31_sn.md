# WITB Lights OFF Hook (VZW31-SN)

## Scope

- Source blueprint: `blueprints/script/witb_switch_light_profiles/v1/witb_lights_off_hook_vzw31sn.yaml`
- Blueprint name: `WITB Lights OFF Hook (Profile: VZW31-SN Switch + Bulb) v2.5.0`
- Domain: `script`
- Home Assistant minimum: `2026.12.1` (`_had_wait` was removed, eliminating the nested-variable scoping dependency; `min_version` is `2026.12.1`)

This script blueprint is an OFF hook profile for WITB actions in setups where smart bulbs are behind an Inovelli VZW31-SN dimmer.

## Primary Behavior

- Accepts optional call `fields:` (`lights`, `transition`, `reason`, `occupancy_entity`); each passed field overrides the corresponding blueprint input, and omitted fields use the configured inputs unchanged.
- Turns off currently available bulbs immediately.
- If bulbs are unavailable/unknown, can recover by toggling Smart Bulb Mode (`0 -> 1`) and retrying.
- Can run Z-Wave ping attempts before config writes.
- Uses recheck loop to enforce OFF as bulbs reconnect.
- When `occupancy_entity` is passed, checks unconditionally that its state is not `'on'` before every bulb `light.turn_off` command (first `light.turn_off` on available bulbs, verify retries, post-reset `light.turn_off`, and recheck loop) and every forced switch `turn_on` command (while letting any in-progress Smart Bulb Mode parameter writes finish and recording reset bookkeeping ahead of the post-reset guards so Smart Bulb Mode stays enabled), skipping the command and stopping the script if the room became occupied again.
- Can emit persistent and/or notify-service diagnostics.

## Script Fields (v2.2.0+, `occupancy_entity` in v2.3.0+)

All fields are optional (`required: false`). Passed values override the configured blueprint inputs; omitted fields leave configured input behavior unchanged:

- `lights` (`entity` selector, domain `light`, `multiple: true`): a non-empty list wins over the configured `lights` input; an empty list (`[]`), `none`, or `''` counts as not supplied, so the hook uses its configured `lights`.
- `transition` (`number`, seconds): replaces the configured `transition` input (including `0`).
- `reason` (`text`): caller context string included in unavailable-bulb power notifications.
- `occupancy_entity` (`entity` selector, domains `binary_sensor` and `input_boolean`, v2.3.0+): when set, every bulb `light.turn_off` command (first `light.turn_off` on available bulbs, verify retries, post-reset `light.turn_off`, and recheck loop) and every forced switch `turn_on` command (pre-toggle and post-toggle during SBM reset) is guarded unconditionally — skipped and the script stops if this entity's state is `'on'`. Calls that omit `occupancy_entity` (such as standalone or dimmer calls) are unchanged. An in-progress SBM parameter toggle (`0 -> 1`) finishes its parameter writes and reset bookkeeping ahead of the post-reset guards before guarding subsequent light commands.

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
- verify and retry: `verify_enabled` (default `true`), `verify_attempts` (default `3`), `verify_delay_ms` (default `600`)
- `check_lights` (optional, default `[]`, v2.4.0): individual bulbs used for the availability, recovery, verify, recheck and notification checks; set it to the member bulbs when `lights` is a light group (a group stays available while any member is). Falls back to the resolved `lights` when empty; commands still target the resolved `lights`.

### Notifications

- `notify_enabled`
- `notify_mode` (`persistent`, `notify`, `both`)
- `notify_service`
- `notify_prefix`
- Mobile tag (v2.4.0+): every `notify_service` call sends `data.tag: "witb-hook-<vzw31_entity>"` so newer phone alerts replace older ones for the same switch; `notify_service` targets that reject unknown `data` keys can fail with `notify_mode` `notify` or `both`
- `notify_notification_id` (default: `witb_vzw31_sn_switch_bulb_off`, made unique per switch automatically as `<default>_<vzw31_entity object ID>`): persistent notification ID; set a custom value only to use a fixed ID instead
- `clear_status_notifications_on_success` (default: `true`): dismiss the status notification when healthy

### Smart Bulb Mode Advanced

- `smart_bulb_mode_param` (default: `52`)
- `smart_bulb_mode_disabled_value` (default: `0`)
- `smart_bulb_mode_enabled_value` (default: `1`)
- `sbm_toggle_delay_ms` (default: `300`)
- `sbm_pause_entities` (default `[]`, v2.5.0+): optional list of entities; while any is `on`, the hook skips every Smart Bulb Mode write (the "ensure" write and the whole reset toggle with its bookkeeping and event), checked at each write point. Light commands, pings and forced switch turn-on commands still run.
- `sbm_last_reset_helper` (optional): `input_datetime` (written directly) or timestamp sensor (updated through the `sbm_reset_event_type` event) that records the last reset; the cooldown is enforced only when it is set
- `sbm_reset_event_type` (default: `witb_switch_light_profile_sbm_reset`)
- `sbm_reset_cooldown_s` (default: `600`) and `sbm_reset_cooldown_helper` (optional `input_number` that overrides it)
- `sbm_skip_if_recovered` (default: `true`): skip the reset when the bulbs have already recovered
- `sbm_force_output_on_during_toggle` (default: `true`): force the switch output ON before and after the toggle

### Local Protection

- `enforce_local_protection` (default: `false`): set `local_protection_select` to `local_protection_option` on each run, to stop the wall paddle cutting power or changing level
- `local_protection_select` (optional, `zwave_js` `select` entity) and `local_protection_option` (optional text, for example `No operation possible`)

## Integration Notes

1. Create a script instance from this blueprint for each room profile.
2. Set room-specific VZW31 entity, recovery settings, and fallback `lights` / `transition` inputs (so the script also works stand-alone).
3. Call the script from your action hook with optional override fields (`lights`, `transition`, `reason`, `occupancy_entity`), or with no fields to use the configured inputs.
