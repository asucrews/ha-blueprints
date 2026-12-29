# WITB Lights Hook Scripts (VZW31-SN)

## Scope

Script blueprints:

- `blueprints/script/witb_switch_light_profiles/v1/witb_lights_on_hook_vzw31sn.yaml` (v2.5.0)
- `blueprints/script/witb_switch_light_profiles/v1/witb_lights_off_hook_vzw31sn.yaml` (v2.5.0)

For Zooz ZEN71 switches in Smart Switch Mode, see the sibling ZEN71 profile docs:

- [WITB Lights ON Hook (ZEN71)](./witb_lights_on_hook_zen71.md) (`witb_lights_on_hook_zen71.yaml`, v1.1.0)
- [WITB Lights OFF Hook (ZEN71)](./witb_lights_off_hook_zen71.md) (`witb_lights_off_hook_zen71.yaml`, v1.1.0)

Both are `domain: script` with minimum Home Assistant `2026.12.1` (`_had_wait` has been removed, eliminating the nested-variable scoping dependency; `min_version` is `2026.12.1`).

## Purpose

These scripts are hook profiles for WITB action flows where smart bulbs may be behind an Inovelli VZW31-SN dimmer.

They add resiliency around bulb availability by:

- optionally toggling Smart Bulb Mode (Parameter 52, `0 -> 1`)
- optionally pinging Z-Wave before parameter writes
- waiting/retrying for bulb availability
- running recheck loops to enforce ON/OFF after reconnect
- optionally sending diagnostic notifications

## Script Fields (v2.2.0+, optional overrides)

Both hooks expose top-level `fields:` so callers (such as WITB+ Actions v3.1.0+) can pass
per-call values that override the configured blueprint inputs. All fields are optional; when
omitted, the configured blueprint inputs and schedules are used unchanged.

- Shared fields (ON + OFF):
  - `lights` (`entity` selector, `light`, `multiple: true`): a non-empty list wins over the configured `lights` input; an empty list (`[]`), `none`, or `''` counts as not supplied, so the hook uses its configured `lights`.
  - `transition` (`number`, seconds): replaces configured `transition` input (including `0`).
  - `reason` (`text`): caller branch label included in power-event notifications.
  - `occupancy_entity` (`entity` selector, domains `binary_sensor` and `input_boolean`, v2.3.0+ / ON unconditional in v2.3.1, passed by WITB+ Actions v3.2.0+ on ON and v3.3.0+ on OFF): when set, every light command (every bulb `light.turn_on`/`light.turn_off` command including the first command, verify retries, post-reset command, and recheck loop, plus pre-/post-toggle forced switch `turn_on` commands) is guarded unconditionally — skipped and the script stops if the entity does not match the desired occupancy state (must be `'on'` for ON hook; must not be `'on'` for OFF hook). Calls that omit `occupancy_entity` (standalone or dimmer calls) are unchanged. On both hooks, an in-progress SBM parameter toggle (`0 -> 1`) finishes its parameter writes and records reset bookkeeping ahead of the post-reset guards before guarding subsequent light commands.
- ON hook only:
  - `brightness_pct` (`number` 0–100, integer percent): skips `fixed` / `day_night` computation. The hook applies `| int(100)`, so fractions are truncated and a non-numeric value falls back to `100`.
  - `is_night` (`boolean`): overrides night time-window check (`_is_night_calc`) and feeds notification context.

> **Hook fallback note:** When the payload `lights` is empty (`[]`, `none`, or `''`), the hook uses its own configured `lights`; a non-empty list wins.

> **WITB+ Actions note:** Users **must** list the room's lights in WITB's `lights` input even when hooks are used in order to start the normal vacancy shutoff, because the initial vacancy-off decision uses `any_light_on` from that list (otherwise `any_light_on` is `false` and the normal vacancy shutoff is skipped). Other paths can still call `lights_off_script`: the verify retry (`verify_retry`), including when a tracked light is `unknown` or `unavailable`, and startup cleanup (`startup_cleanup`), based on the `auto_tag_lights` auto-tag.

## Shared Inputs

### Fallback Target / Transition Inputs

- `lights` (default: `[]`): fallback light targets when `lights` field is not supplied (`[]`, `none`, `''`, or omitted).
- `transition` (default: `0`): fallback transition seconds when `transition` field is omitted.

### VZW31-SN Device

- `check_lights` (default: `[]`, v2.4.0): individual bulbs used for health, verify, recheck and notification checks (set to the member bulbs when `lights` is a light group)
- `vzw31_entity` (required, `zwave_js` entity)
- `vzw31_node_status` (optional)
- `vzw31_ping_button` (optional)

### Ping Controls

- `ping_attempts` (default: `2`)
- `ping_timeout_s` (default: `8`)
- `ping_retry_delay_s` (default: `1`)

### Recovery/Timing

- `power_on_delay_ms` (default: `250`)
- `availability_timeout_s` (default: `10`)
- `settle_after_rejoin_ms` (default: `750`)
- `recheck_enabled` (default: `true`)
- `recheck_interval_s` (default: `10`)
- `recheck_attempts` (default: `6`)
- `reset_power_if_unavailable` (default: `true`)
- `ensure_smart_bulb_mode_enabled` (default: `true`)
- `verify_enabled` (default: `true`), `verify_attempts` (default: `3`), `verify_delay_ms` (default: `600`)

### Notifications

- `notify_enabled` (default: `true`)
- `notify_mode` (`persistent`, `notify`, `both`; default: `persistent`)
- `notify_service` (default: empty)
- `notify_prefix` (default: `WITB`)
- `notify_notification_id` (default: `witb_vzw31_sn_switch_bulb_on` / `witb_vzw31_sn_switch_bulb_off`, made unique per switch automatically as `<default>_<vzw31_entity object ID>`) and `clear_status_notifications_on_success` (default: `true`)

### Smart Bulb Mode Advanced

- `smart_bulb_mode_param` (default: `52`)
- `smart_bulb_mode_disabled_value` (default: `0`)
- `smart_bulb_mode_enabled_value` (default: `1`)
- `sbm_toggle_delay_ms` (default: `300`)
- `sbm_pause_entities` (default `[]`, v2.5.0+): optional list of entities; while any is `on`, the hook skips every Smart Bulb Mode write (the "ensure" write and the whole reset toggle with its bookkeeping and event), checked at each write point. Light commands, pings and forced switch turn-on commands still run.
- `sbm_last_reset_helper`, `sbm_reset_event_type` (default: `witb_switch_light_profile_sbm_reset`), `sbm_reset_cooldown_s` (default: `600`), `sbm_reset_cooldown_helper`
- `sbm_skip_if_recovered` (default: `true`), `sbm_force_output_on_during_toggle` (default: `true`)

### Local Protection

- `enforce_local_protection` (default: `false`), `local_protection_select`, `local_protection_option`: set the VZW31-SN local protection select to the chosen option on each run

## ON Script Specific

Additional inputs (`fixed` or `day_night` schedule, used when `brightness_pct` field is omitted) and optional fields:

- `brightness_pct` field (optional integer percent 0–100; skips `fixed` / `day_night` computation when passed; applies `| int(100)`, so fractions are truncated and a non-numeric value falls back to `100`)
- `is_night` field (optional boolean; overrides night time-window calculation when passed)
- `occupancy_entity` field (optional `binary_sensor` or `input_boolean`, v2.3.0+, unconditional in v2.3.1; skips every bulb `light.turn_on` and forced switch `turn_on` command and stops if not `'on'`)

Behavior highlights:

- If bulbs are unavailable, can perform SBM reset and retry.
- Enforces brightness every run (helps recover day/night intended level after outages).

## OFF Script Specific

Additional input and optional field:

- `recheck_only_if_any_missing` (default: `true`)
- `occupancy_entity` field (optional `binary_sensor` or `input_boolean`, v2.3.0+; skips every bulb `light.turn_off` command and forced switch `turn_on` command and stops if `'on'`)

Behavior highlights:

- Turns off currently available bulbs immediately.
- Optionally performs SBM reset and recheck loop so late-recovering bulbs still get turned off.

## Integration Notes

1. Create script entities from each script blueprint.
2. Configure per-room VZW31, recovery options, and fallback `lights` / brightness / `transition` inputs on each script instance.
3. Call these scripts from your automation hook points with optional override fields (`lights`, `brightness_pct`, `transition`, `is_night`, `reason`, `occupancy_entity`), or omit fields when triggering stand-alone to use the configured inputs.
4. Start with default recovery settings, then tune recheck and notification behavior to match device reliability.
