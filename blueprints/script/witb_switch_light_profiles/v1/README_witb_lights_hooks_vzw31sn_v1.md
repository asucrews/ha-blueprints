# WITB Lights Hook Scripts (VZW31-SN Profile)

This folder contains script blueprints used as ON/OFF hook implementations for WITB Actions when bulbs are behind an Inovelli VZW31-SN dimmer.

## Files

- `witb_lights_on_hook_vzw31sn.yaml`
- `witb_lights_off_hook_vzw31sn.yaml`
- `witb_profile_package_template.yaml` (optional helper package template for per-room SBM cooldown/last-reset tracking; filter its `witb_switch_light_profile_sbm_reset` trigger by `event_data.switch_entity` per room so resets do not cross-trigger other rooms)

## Purpose

These scripts are designed to improve reliability when smart bulbs may be unavailable after power events:

- Optional Smart Bulb Mode toggle (`Parameter 52`: `0 -> 1`) to recover bulbs.
- Optional Z-Wave health check/ping before config writes.
- Recheck loops to enforce ON/OFF after bulbs reconnect.
- Optional notifications to distinguish power events from device issues.
- Bulb command error handling (v2.4.2+): bulb `light.turn_on` / `light.turn_off` steps use `continue_on_error: true`, so a failed bulb command no longer stops the hook and the verify loop resends it when verify is enabled; with verify disabled there is no verification retry, though missing-bulb recovery and recheck still run independently.

## Usage Model

Create script instances from these script blueprints (v2.2.0+), configuring the room's VZW31-SN
device and fallback `lights` / `transition` / `brightness_*` inputs so the scripts also work
stand-alone (for example from a wall dimmer automation).

Automations such as WITB+ Actions v3.1.0+ (v3.2.0+ for ON `occupancy_entity`, v3.3.0+ for OFF `occupancy_entity`) can override those
inputs per call using the script's optional `fields:`:

- **ON hook (`witb_lights_on_hook_vzw31sn.yaml`, v2.5.0, min HA `2026.12.1`)**:
  - *Home Assistant minimum*: `homeassistant.min_version` is `2026.12.1` (`v2.3.1` removed `_had_wait`, eliminating the 2025.4+ nested-variable scoping dependency).
  - `lights` (optional, list of `light` entities): a non-empty list wins over the configured `lights` input; an empty list (`[]`), `none`, or `''` counts as not supplied, so the hook uses its configured `lights`.
  - `check_lights` (optional blueprint input, list of `light` entities, default `[]`, v2.4.0+): individual bulbs used for every availability, SBM recovery, verify, recheck, and notification check (falling back to the resolved `lights` when empty). Set this to member bulbs when `lights` is a ZHA/HA light group (since a group stays available while any member is reachable) so any single missing bulb triggers recovery and alerts while commands still target the resolved `lights`.
  - `brightness_pct` (optional, integer percent 0–100): skips the `fixed` / `day_night` computation. The hook applies `| int(100)`, so fractions are truncated and a non-numeric value falls back to `100`.
  - `transition` (optional, number seconds): replaces configured `transition` input.
  - `is_night` (optional, boolean): overrides the night time-window check (used by `day_night` mode when `brightness_pct` is omitted, and in notifications).
  - `reason` (optional, text): caller branch label included in power-event notifications.
  - `occupancy_entity` (optional, `binary_sensor` or `input_boolean`, v2.3.0+, unconditional in v2.3.1): when set, every light command (bulb `light.turn_on` commands including the first `turn_on`, verify retries, and recheck loop, plus pre-/post-toggle forced switch `turn_on` commands) is guarded unconditionally — if the entity's state is not `'on'`, the light command is skipped and the script stops. An in-progress Smart Bulb Mode parameter toggle (`0 -> 1`) finishes both parameter writes and records its reset bookkeeping ahead of the post-reset guards before stopping subsequent light commands. Calls that omit `occupancy_entity` are unchanged.
- **OFF hook (`witb_lights_off_hook_vzw31sn.yaml`, v2.5.0, min HA `2026.12.1`)**:
  - *Home Assistant minimum*: `homeassistant.min_version` is `2026.12.1` (`_had_wait` was removed, eliminating the 2025.4+ nested-variable scoping dependency).
  - `lights` (optional, list of `light` entities): a non-empty list wins over the configured `lights` input; an empty list (`[]`), `none`, or `''` counts as not supplied, so the hook uses its configured `lights`.
  - `check_lights` (optional blueprint input, list of `light` entities, default `[]`, v2.4.0+): individual bulbs used for every availability, SBM recovery, verify, recheck, and notification check (falling back to the resolved `lights` when empty). Commands still target the resolved `lights`.
  - `transition` (optional, number seconds): replaces configured `transition` input.
  - `reason` (optional, text): caller branch label included in power-event notifications.
  - `occupancy_entity` (optional, `binary_sensor` or `input_boolean`, v2.3.0+): when set, every bulb `light.turn_off` command (first `light.turn_off` on available bulbs, verify retries, post-reset `light.turn_off`, and recheck loop) and every forced switch `turn_on` command (pre-toggle and post-toggle during SBM reset) is guarded unconditionally — if the entity's state is `'on'`, the light command is skipped and the script stops. An in-progress Smart Bulb Mode parameter toggle (`0 -> 1`) finishes both parameter writes and records its reset bookkeeping ahead of the post-reset guards before stopping subsequent light commands. Calls that omit `occupancy_entity` (such as standalone or dimmer calls) are unchanged.
- **SBM pause (v2.5.0+, ON & OFF hooks)**: optional input `sbm_pause_entities` (default `[]`, list of entities). While any listed entity is `on`, the hook skips every Smart Bulb Mode write (the "ensure enabled" parameter write, and the whole reset toggle with its reset bookkeeping and event). The check runs at each write point, so a hook that started before the entity turned on still skips later writes. Light commands, pings and forced switch turn-on commands are unchanged; with the default empty list behaviour is identical to v2.4.3.
- **Mobile notification tag (v2.4.0+, ON & OFF hooks)**: every `notify_service` call includes `data.tag: "witb-hook-<vzw31_entity>"` (e.g. `witb-hook-light.example_light_switch`) so newer phone alerts replace older ones for the same switch. `notify.mobile_app_*` accepts `data.tag`; non-mobile `notify.*` services that reject unknown `data` keys may fail if `notify_mode` is `notify` or `both`.
- **Persistent notification IDs (v2.4.3+, ON & OFF hooks)**: the `_power` / `_device` / `_status` IDs share one base ID that is per-switch by default (`<notify_notification_id default>_<vzw31_entity object ID>`, e.g. `witb_vzw31_sn_switch_bulb_on_example_light_switch`) so rooms no longer overwrite each other's persistent notifications. A custom `notify_notification_id` is used unchanged.

When any field is omitted (or `lights` is `[]`, `none`, or `''`), the script falls back to its configured blueprint inputs unchanged.

> **WITB+ Actions note:** When called from WITB+ Actions, users **must** still list the room's lights in WITB's `lights` input to start the normal vacancy shutoff, because the initial vacancy-off decision uses `any_light_on` from that list (otherwise `any_light_on` is `false` and the normal vacancy shutoff is skipped). Other paths can still call `lights_off_script`: the verify retry (`verify_retry`), including when a tracked light is `unknown` or `unavailable`, and startup cleanup (`startup_cleanup`), based on the `auto_tag_lights` auto-tag.

Detailed field and input documentation is in:
- `docs/blueprints/witb_lights_on_hook_vzw31_sn.md`
- `docs/blueprints/witb_lights_off_hook_vzw31_sn.md`
- `docs/blueprints/witb_lights_hooks.md` (combined overview)
