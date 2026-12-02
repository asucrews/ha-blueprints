# WITB Lights ON Hook (VZW31-SN)

## Scope

- Source blueprint: `blueprints/script/witb_switch_light_profiles/v1/witb_lights_on_hook_vzw31sn.yaml`
- Previous filename: `blueprints/script/witb_switch_light_profiles/v1/final_updated_witb_hook_on_vzw31sn_no_value_source_cleaned_final.yaml`
- Blueprint name: `WITB Lights ON Hook (Profile: VZW31-SN Switch + Bulb) v2.3.1`
- Domain: `script`
- Home Assistant minimum: `2025.4.0` (`v2.3.1` removed `_had_wait`, eliminating the nested-variable scoping dependency; `min_version` remains `2025.4.0`)

This script blueprint is an ON hook profile for WITB actions in setups where smart bulbs are behind an Inovelli VZW31-SN dimmer.

## Primary Behavior

- Accepts optional call `fields:` (`lights`, `brightness_pct`, `transition`, `is_night`, `reason`, `occupancy_entity`); each passed field overrides the corresponding blueprint input, and omitted fields use the configured inputs unchanged.
- When `brightness_pct` is passed, it is converted as an integer percent (`| int(100)`, truncating fractions and falling back to `100` if non-numeric) and skips the `fixed` / `day_night` brightness computation.
- If bulbs are unavailable/unknown, can recover power path by toggling Smart Bulb Mode (`0 -> 1`).
- Can run Z-Wave ping attempts before config writes when node reachability is questionable.
- Waits for availability and runs recheck loops for late-recovering bulbs.
- When `occupancy_entity` is passed, checks unconditionally that its state is `'on'` before every light command (all bulb `light.turn_on` calls including the first `turn_on`, verify retries, and recheck loop, plus pre-/post-toggle forced switch `turn_on` calls; while letting any in-progress Smart Bulb Mode parameter writes finish and recording reset bookkeeping ahead of the post-reset guards), skipping the command and stopping the script if the room is no longer occupied.
- Enforces brightness on each ON run (useful for day/night recovery after outages).
- Can emit persistent and/or notify-service diagnostics.

## Script Fields (v2.2.0+, `occupancy_entity` in v2.3.0+, unconditional in v2.3.1)

All fields are optional (`required: false`). Passed values override the configured blueprint inputs; omitted fields leave configured input behavior unchanged:

- `lights` (`entity` selector, domain `light`, `multiple: true`): a non-empty list wins over the configured `lights` input; an empty list (`[]`), `none`, or `''` counts as not supplied, so the hook uses its configured `lights`.
- `brightness_pct` (`number` 0–100, integer percent): skips the `fixed` / `day_night` computation. The hook applies `| int(100)`, so fractions are truncated and a non-numeric value falls back to `100`.
- `transition` (`number`, seconds): replaces the configured `transition` input (including `0`).
- `is_night` (`boolean`): overrides the night time-window check (`_is_night_calc`) and feeds notification context.
- `reason` (`text`): caller context string included in unavailable-bulb power notifications.
- `occupancy_entity` (`entity` selector, domains `binary_sensor` and `input_boolean`, v2.3.0+): when set, every light command (`light.turn_on` on bulbs including the first `turn_on`, verify retries, and recheck loop, plus forced switch `turn_on` commands) is guarded unconditionally — skipped and the script stops if this entity's state is not `'on'`. An in-progress SBM parameter toggle (`0 -> 1`) finishes its parameter writes and reset bookkeeping ahead of the post-reset guards before guarding subsequent light commands; omitting `occupancy_entity` leaves behavior unchanged.

## Inputs

### Core / Fallback Payload Inputs

- `lights` (optional, default `[]`): fallback light entity IDs used when the `lights` field is not supplied (`[]`, `none`, `''`, or omitted).
- `brightness_mode` (`fixed` / `day_night`), `brightness_pct` (default `100`), `brightness_day_pct`, `brightness_night_pct`, and optional brightness/night-window helpers: used when `brightness_pct` field is not passed.
- `transition` (optional, default `0`): fallback transition seconds used when `transition` field is not passed.

### Device/Recovery

- `vzw31_entity` (required)
- optional: `vzw31_node_status`, `vzw31_ping_button`
- ping controls: `ping_attempts`, `ping_timeout_s`, `ping_retry_delay_s`
- timing: `power_on_delay_ms`, `availability_timeout_s`, `settle_after_rejoin_ms`
- recheck: `recheck_enabled`, `recheck_interval_s`, `recheck_attempts`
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
2. Set room-specific VZW31 entity, recovery settings, and fallback `lights` / brightness / `transition` inputs (so the script also works stand-alone).
3. Call the script from your action hook with optional override fields (`lights`, `brightness_pct`, `transition`, `is_night`, `reason`, `occupancy_entity`), or with no fields to use the configured inputs.
