# WITB Lights ON Hook (ZEN71)

## Scope

- Source blueprint: `blueprints/script/witb_switch_light_profiles/v1/witb_lights_on_hook_zen71.yaml`
- Blueprint name: `WITB Lights ON Hook (Profile: ZEN71 Switch + Bulb) v1.1.0`
- Domain: `script`
- Home Assistant minimum: `2026.12.1`

This script blueprint is an ON hook profile for WITB / WITB+ Actions in setups where smart bulbs sit behind a Zooz ZEN71 Z-Wave switch configured in Smart Switch Mode (`Local and Z-Wave control disabled`, keeping the relay locked ON while paddles send scene events). The ZEN71 `switch` entity's `on`/`off` state reports paddle state rather than bulb power, so health checks evaluate `zen71_node_status` (`== 'alive'` when configured) and entity availability instead of switch state.

## Primary Behavior

- Accepts optional call `fields:` (`lights`, `brightness_pct`, `transition`, `is_night`, `reason`, `occupancy_entity`); each passed field overrides the corresponding blueprint input, and omitted fields use the configured inputs unchanged.
- Uses `mode: queued` (`max: 2`, `max_exceeded: silent`) so an in-progress power-cycle cannot be interrupted between unlocking Smart Switch Mode and re-locking it.
- When `brightness_pct` is passed, converts it as an integer percent (`| int(100)`, truncating fractions and falling back to `100` if non-numeric) and skips `fixed` / `day_night` computation.
- Checks Z-Wave health (`zen71_node_status == 'alive'` when set, plus switch/select availability) and optionally pings via `zen71_ping_button` if unreachable.
- If any bulb in `check_lights` (or resolved `lights` when `check_lights` is empty) is `unavailable`/`unknown`, the ZEN71 is OK, and cooldown has elapsed, power-cycles the relay (`switch.turn_on` sync -> unlock Smart Switch Mode -> `switch.turn_off` -> `power_off_duration_ms` -> `switch.turn_on` -> lock Smart Switch Mode via `switch.turn_on` before selecting `smart_switch_mode_locked_option`).
- Optionally ensures Smart Switch Mode stays locked (`switch.turn_on` immediately before selecting `smart_switch_mode_locked_option`).
- Waits up to `availability_timeout_s` + `settle_after_rejoin_ms`, turns on available bulbs, runs verify retries and a recheck loop for late-recovering bulbs.
- When `occupancy_entity` is passed, checks that its state is `'on'` before every bulb `light.turn_on` command and before starting a new power-cycle (letting an in-progress power-cycle finish re-locking Smart Switch Mode first), skipping the command and stopping the script if the room is no longer occupied.
- Emits persistent and/or mobile `notify_service` diagnostics tagged `witb-hook-<zen71_switch>` and clears status notifications on a clean success.

## Script Fields

All fields are optional (`required: false`). Passed values override the configured blueprint inputs; omitted fields leave configured input behavior unchanged:

- `lights` (`entity` selector, domain `light`, `multiple: true`): a non-empty list wins over the configured `lights` input; an empty list (`[]`), `none`, or `''` counts as not supplied, so the hook uses its configured `lights`.
- `brightness_pct` (`number` 0–100, integer percent): skips `fixed` / `day_night` computation (`| int(100)`).
- `transition` (`number`, seconds): replaces the configured `transition` input (including `0`).
- `is_night` (`boolean`): overrides the night time-window check and feeds notification context.
- `reason` (`text`): caller context string included in unavailable-bulb power notifications.
- `occupancy_entity` (`entity` selector, domains `binary_sensor` and `input_boolean`): when set, every bulb `light.turn_on` command (and starting a new power-cycle) is skipped and the script stops if this entity's state is not `'on'`.

## Inputs

### Core / Fallback Payload Inputs

- `zen71_switch` (required, `zwave_js` `switch` entity, e.g. `switch.example_light_switch`)
- `smart_switch_mode_select` (required, `select` entity, e.g. `select.example_light_switch_smart_switch_mode`)
- `lights` (optional, default `[]`): fallback light entity IDs when the `lights` field is not supplied.
- `check_lights` (optional, default `[]`): individual member bulbs checked for health/verify/recheck/notifications when `lights` is a light group; falls back to resolved `lights` when empty.
- `transition` (optional, default `0`): fallback transition seconds.

### Brightness (inputs mode)

- `brightness_mode` (`fixed` / `day_night`, default `fixed`), `brightness_pct` (default `100`), `brightness_day_pct` (default `100`), `brightness_night_pct` (default `10`), `brightness_day_helper`, `brightness_night_helper`, `night_start_time` (`22:00:00`), `night_end_time` (`06:00:00`), `night_start_helper`, `night_end_helper`.

### Smart Switch Mode & Power-Cycle

- `sbm_pause_entities` (default `[]`, v1.1.0+): optional list of entities; while any is `on`, the hook skips every Smart Switch Mode write (the "ensure" write and the whole reset toggle with its bookkeeping and event), checked at each write point. Light commands, pings and forced switch turn-on commands still run.
- `ensure_smart_switch_mode` (default `true`), `smart_switch_mode_locked_option` (`Local and Z-Wave control disabled`), `smart_switch_mode_unlocked_option` (`Local and Z-Wave control enabled`)
- `reset_power_if_unavailable` (default `true`), `sbm_last_reset_helper`, `sbm_reset_event_type` (`witb_switch_light_profile_sbm_reset`), `sbm_reset_cooldown_s` (`600`), `sbm_reset_cooldown_helper`, `sbm_toggle_delay_ms` (`300`), `power_off_duration_ms` (`3000`), `sbm_skip_if_recovered` (`true`)

### Reliability

- Optional: `zen71_node_status`, `zen71_ping_button`
- Ping controls: `ping_attempts` (`2`), `ping_timeout_s` (`8`), `ping_retry_delay_s` (`1`)
- Timing: `power_on_delay_ms` (`250`), `availability_timeout_s` (`10`), `settle_after_rejoin_ms` (`750`)
- Recheck & verify: `recheck_enabled` (`true`), `recheck_interval_s` (`10`), `recheck_attempts` (`6`), `recheck_only_if_any_missing` (`true`), `verify_enabled` (`true`), `verify_attempts` (`3`), `verify_delay_ms` (`600`)

### Notifications

- `notify_enabled` (`true`), `notify_mode` (`persistent`, `notify`, `both`), `notify_service` (`""`), `notify_prefix` (`WITB`), `notify_notification_id` (`witb_zen71_switch_bulb_on`, made unique per switch automatically as `<default>_<zen71_switch object ID>`), `clear_status_notifications_on_success` (`true`)

## Setup Order

1. Pair the Zooz ZEN71 switch in Z-Wave JS and set Smart Switch Mode to `Local and Z-Wave control disabled`.
2. Optionally adapt [`witb_profile_package_template.yaml`](../../blueprints/script/witb_switch_light_profiles/v1/witb_profile_package_template.yaml) by hand for ZEN71 reset cooldown helpers (`zen71` IDs and `switch_entity:` event filter).
3. Create a script instance from `witb_lights_on_hook_zen71.yaml` per room, binding `zen71_switch`, `smart_switch_mode_select`, recovery/reliability inputs, and fallback `lights` / brightness / `transition`.
4. Call the script from WITB+ Actions or paddle scene automations with optional override fields (`lights`, `brightness_pct`, `transition`, `is_night`, `reason`, `occupancy_entity`).
