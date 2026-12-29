# WITB Lights OFF Hook (ZEN71)

## Scope

- Source blueprint: `blueprints/script/witb_switch_light_profiles/v1/witb_lights_off_hook_zen71.yaml`
- Blueprint name: `WITB Lights OFF Hook (Profile: ZEN71 Switch + Bulb) v1.1.0`
- Domain: `script`
- Home Assistant minimum: `2026.12.1`

This script blueprint is an OFF hook profile for WITB / WITB+ Actions in setups where smart bulbs sit behind a Zooz ZEN71 Z-Wave switch configured in Smart Switch Mode (`Local and Z-Wave control disabled`). The ZEN71 `switch` entity's `on`/`off` state reports paddle state rather than bulb power, so this script never gates on switch state and never power-cycles the relay (unreachable bulbs are already dark and the relay never cuts bulb power).

## Primary Behavior

- Accepts optional call `fields:` (`lights`, `transition`, `reason`, `occupancy_entity`); each passed field overrides the corresponding blueprint input, and omitted fields use the configured inputs unchanged.
- Runs in `mode: restart` (no Smart Switch Mode unlock window).
- Checks Z-Wave health (`zen71_node_status == 'alive'` when set, plus switch/select availability) and optionally pings via `zen71_ping_button` when `ensure_smart_switch_mode` is enabled.
- Optionally ensures Smart Switch Mode stays locked (`switch.turn_on` immediately before selecting `smart_switch_mode_locked_option`).
- Turns off currently available bulbs immediately, verifies/retries up to `verify_attempts` times, and runs a recheck loop to turn off late-recovering bulbs.
- When `occupancy_entity` is passed, checks that its state is not `'on'` before every bulb `light.turn_off` command (initial OFF, verify retries, and recheck loop), skipping the command and stopping the script if the room became occupied again.
- Emits persistent and/or mobile `notify_service` diagnostics tagged `witb-hook-<zen71_switch>` and clears status notifications on a clean success.

## Script Fields

All fields are optional (`required: false`). Passed values override the configured blueprint inputs; omitted fields leave configured input behavior unchanged:

- `lights` (`entity` selector, domain `light`, `multiple: true`): a non-empty list wins over the configured `lights` input; an empty list (`[]`), `none`, or `''` counts as not supplied, so the hook uses its configured `lights`.
- `transition` (`number`, seconds): replaces the configured `transition` input (including `0`).
- `reason` (`text`): caller context string included in unavailable-bulb notifications.
- `occupancy_entity` (`entity` selector, domains `binary_sensor` and `input_boolean`): when set, every bulb `light.turn_off` command is skipped and the script stops if this entity's state is `'on'`.

## Inputs

### Core / Fallback Payload Inputs

- `zen71_switch` (required, `zwave_js` `switch` entity, e.g. `switch.example_light_switch`)
- `smart_switch_mode_select` (required, `select` entity, e.g. `select.example_light_switch_smart_switch_mode`)
- `lights` (optional, default `[]`): fallback light entity IDs when the `lights` field is not supplied.
- `check_lights` (optional, default `[]`): individual member bulbs checked for availability/verify/recheck/notifications when `lights` is a light group; falls back to resolved `lights` when empty.
- `transition` (optional, default `0`): fallback transition seconds.

### Smart Switch Mode

- `sbm_pause_entities` (default `[]`, v1.1.0+): optional list of entities; while any is `on`, the hook skips every Smart Switch Mode write (the "ensure" write and the whole reset toggle with its bookkeeping and event), checked at each write point. Light commands, pings and forced switch turn-on commands still run.
- `ensure_smart_switch_mode` (default `true`): runs `switch.turn_on` immediately before selecting the locked Smart Switch Mode option when reachable and not already set.
- `smart_switch_mode_locked_option` (default `Local and Z-Wave control disabled`)

### Reliability

- Optional: `zen71_node_status`, `zen71_ping_button`
- Ping controls: `ping_attempts` (`2`), `ping_timeout_s` (`8`), `ping_retry_delay_s` (`1`)
- Recheck & verify: `recheck_enabled` (`true`), `recheck_interval_s` (`10`), `recheck_attempts` (`6`), `recheck_only_if_any_missing` (`true`), `verify_enabled` (`true`), `verify_attempts` (`3`), `verify_delay_ms` (`600`)

### Notifications

- `notify_enabled` (`true`), `notify_mode` (`persistent`, `notify`, `both`), `notify_service` (`""`), `notify_prefix` (`WITB`), `notify_notification_id` (`witb_zen71_switch_bulb_off`, made unique per switch automatically as `<default>_<zen71_switch object ID>`), `clear_status_notifications_on_success` (`true`)

## Setup Order

1. Pair the Zooz ZEN71 switch in Z-Wave JS and set Smart Switch Mode to `Local and Z-Wave control disabled`.
2. Create a script instance from `witb_lights_off_hook_zen71.yaml` per room, binding `zen71_switch`, `smart_switch_mode_select`, reliability inputs, and fallback `lights` / `transition`.
3. Call the script from WITB+ Actions or paddle scene automations with optional override fields (`lights`, `transition`, `reason`, `occupancy_entity`), or omit fields when triggering stand-alone.
