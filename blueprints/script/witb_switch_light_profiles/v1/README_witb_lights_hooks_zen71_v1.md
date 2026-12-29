# WITB Lights Hook Scripts (Zooz ZEN71 Profile)

This folder includes script blueprints used as ON/OFF hook implementations for WITB / WITB+ Actions when smart bulbs sit behind a Zooz ZEN71 Z-Wave switch configured in Smart Switch Mode (`Local and Z-Wave control disabled`, so the relay stays locked ON and paddles send scene events).

## Files

- `witb_lights_on_hook_zen71.yaml` (`v1.1.0`, min HA `2026.12.1`)
- `witb_lights_off_hook_zen71.yaml` (`v1.1.0`, min HA `2026.12.1`)
- `CHANGELOG_witb_lights_hooks_zen71.md`
- `witb_profile_package_template.yaml` (optional helper package template; its IDs are VZW31-named and must be adapted by hand for ZEN71 rooms — see [Cooldown Package Pattern](#cooldown-package-pattern))
- Note: `rooms.yaml` in this directory lists VZW31 rooms only (generator input); ZEN71 rooms are configured by hand.

## Purpose & Hardware Notes

- **No raw parameter writes:** Smart Switch Mode is managed solely through the Z-Wave JS `select` entity (`select.select_option`), using option labels rather than raw Z-Wave configuration parameter numbers.
- **Switch on/off state is never a power indicator:** On a ZEN71 with Smart Switch Mode locked, `switch.example_light_switch` reports paddle state (for example `'off'` while bulbs are powered). Health checks evaluate Z-Wave node status (when `zen71_node_status` is configured, the node counts as OK **only** when its state is `'alive'`; `unknown`/`unavailable`/`dead`/`asleep` are all not OK) plus entity availability (`not in ['unavailable', 'unknown', '']`), and never gate on the switch's `'on'`/`'off'` state. When `zen71_node_status` is omitted, entity availability alone is checked.
- **ON hook power-cycle recovery:** When any bulb in `check_lights` (or resolved `lights` when `check_lights` is empty) is unavailable/unknown, the ON hook can automatically power-cycle the relay (~3 s dark period via `switch.turn_off` -> `power_off_duration_ms` -> `switch.turn_on`, bounded by cooldown and ping recovery).
- **Concurrency (`queued` ON vs `restart` OFF) & safe locking:** The ON hook uses `mode: queued` (`max: 2`, `max_exceeded: silent`) rather than `mode: restart` because a restart between unlocking Smart Switch Mode and re-locking it would abort the sequence and leave the ZEN71 unlocked (allowing a paddle press to cut power to the smart bulbs). A repeat ON call waits for the active run to finish, and a third call is dropped silently. The OFF hook has no unlock window so it keeps `mode: restart`. Every lock step (power-cycle end, ON ensure-locked, OFF ensure-locked) runs `switch.turn_on` immediately before selecting `smart_switch_mode_locked_option`, so no path can lock the relay while off (if the OFF hook runs during an ON cycle, its ensure-locked step simply ends the dark period early and re-locks).
- **Group availability & `check_lights`:** A ZHA/HA light group stays available (`'on'`/`'off'`) as long as **any** member bulb is reachable, so checking only the group entity hides a single dropped bulb. Set `check_lights` to the individual member bulbs whenever `lights` is a light group: every availability, missing-bulb recovery, verify, recheck, and notification decision uses `check_lights` (falling back to the resolved `lights` when empty), so **any single missing bulb** triggers recovery and notifications while normal ON/OFF commands still target the resolved `lights` (the group).
- **Bulb command error handling (v1.0.3+):** Bulb `light.turn_on` / `light.turn_off` steps use `continue_on_error: true`, so a failed bulb command no longer stops the hook and the verify loop resends it when verify is enabled; with verify disabled there is no verification retry, though missing-bulb recovery and recheck still run independently.

## Payload Contract (`fields:`)

Automations such as WITB+ Actions v3.1.0+ (v3.2.0+ for ON `occupancy_entity`, v3.3.0+ for OFF `occupancy_entity`) can pass per-call overrides via `fields:`. When a field is omitted (or `lights` is `[]`, `none`, or `''`), the script falls back to its configured blueprint inputs so the hooks also work stand-alone (for example from a paddle scene automation).

- **ON hook (`witb_lights_on_hook_zen71.yaml`, v1.1.0):**
  - `lights` (optional, list of `light` entities): a non-empty list wins over the configured `lights` input; an empty list (`[]`), `none`, or `''` counts as not supplied, so the hook uses its configured `lights`.
  - `brightness_pct` (optional, integer percent `0`–`100`): skips `fixed` / `day_night` computation. Applies `| int(100)`, so fractions are truncated and non-numeric values fall back to `100`.
  - `transition` (optional, number seconds): replaces the configured `transition` input (including `0`).
  - `is_night` (optional, boolean): overrides the configured night time-window check (`day_night` mode when `brightness_pct` is omitted) and notification context.
  - `reason` (optional, text): caller branch label included in power-event notifications.
  - `occupancy_entity` (optional, `binary_sensor` or `input_boolean`): when set, every bulb `light.turn_on` command (and starting a new power-cycle) is skipped and the script stops if the entity's state is not `'on'`. An in-progress power-cycle finishes re-locking Smart Switch Mode before stopping subsequent light commands.

- **OFF hook (`witb_lights_off_hook_zen71.yaml`, v1.1.0):**
  - `lights` (optional, list of `light` entities): a non-empty list wins over the configured `lights` input; an empty list (`[]`), `none`, or `''` counts as not supplied, so the hook uses its configured `lights`.
  - `transition` (optional, number seconds): replaces the configured `transition` input (including `0`).
  - `reason` (optional, text): caller branch label included in power-event notifications.
  - `occupancy_entity` (optional, `binary_sensor` or `input_boolean`): when set, every bulb `light.turn_off` command is skipped and the script stops if the entity's state is `'on'`.

> **WITB+ Actions note:** When called from WITB+ Actions, list the room's lights in WITB's `lights` input as well as the hook's fallback `lights` input, because WITB's initial vacancy-off decision checks `any_light_on` from that list.

## Blueprint Inputs

### Core (ON & OFF)

- `zen71_switch` (required, `zwave_js` `switch` entity, e.g., `switch.example_light_switch`): ZEN71 switch entity used for power-cycle `switch.turn_off`/`switch.turn_on` commands (ON hook), lock-before-select `switch.turn_on` calls (both hooks), availability checks, and reset event attribution (`switch_entity`).
- `smart_switch_mode_select` (required, `select` entity, e.g., `select.example_light_switch_smart_switch_mode`): Z-Wave JS "Smart switch mode" select entity.
- `lights` (default `[]`): fallback `light` entity list when caller `lights` is empty/omitted.
- `check_lights` (default `[]`): optional list of individual `light` entities used for all availability, missing-bulb recovery, verify, recheck, and notification decisions. Set to member bulbs when `lights` is a ZHA/HA light group so any single missing bulb triggers recovery/verify/notify. Falls back to the resolved `lights` when empty. Normal commands still target the resolved `lights` (recheck retries for missing bulbs may target the individual recovered bulbs).
- `transition` (default `0`): fallback transition in seconds.

### Brightness — inputs mode (ON only)

Used when the `brightness_pct` payload field is omitted:

- `brightness_mode` (`fixed` | `day_night`, default `fixed`)
- `brightness_pct` (default `100`): used in `fixed` mode.
- `brightness_day_pct` (default `100`), `brightness_night_pct` (default `10`)
- `brightness_day_helper`, `brightness_night_helper` (optional `input_number` overrides)
- `night_start_time` (default `'22:00:00'`), `night_end_time` (default `'06:00:00'`)
- `night_start_helper`, `night_end_helper` (optional `input_datetime` overrides)

### Smart Switch Mode & Power-Cycle

- Both hooks:
  - `ensure_smart_switch_mode` (default `true`): runs `switch.turn_on` immediately before selecting `smart_switch_mode_locked_option` when the ZEN71 node/entities are OK and the select entity is not already on that option.
  - `sbm_pause_entities` (default `[]`, v1.1.0+): optional list of entities; while any is `on`, the hook skips every Smart Switch Mode write (the "ensure" write and the whole reset toggle with its bookkeeping and event), checked at each write point. Light commands, pings and forced switch turn-on commands still run.
  - `smart_switch_mode_locked_option` (default `'Local and Z-Wave control disabled'`)
- ON hook only:
  - `smart_switch_mode_unlocked_option` (default `'Local and Z-Wave control enabled'`)
  - `reset_power_if_unavailable` (default `true`): enables power-cycle recovery when any bulb in `check_lights` (or resolved `lights`) is `unavailable`/`unknown`.
  - `sbm_last_reset_helper` (default `''`): optional `input_datetime.*` or template timestamp sensor used to enforce cooldown.
  - `sbm_reset_event_type` (default `witb_switch_light_profile_sbm_reset`): event fired on power-cycle with `switch_entity: <zen71_switch>`.
  - `sbm_reset_cooldown_s` (default `600`), `sbm_reset_cooldown_helper` (optional `input_number` override).
  - `sbm_toggle_delay_ms` (default `300`): delay after selecting the unlocked option before `switch.turn_off`.
  - `power_off_duration_ms` (default `3000`): dark period duration (ms) between `switch.turn_off` and `switch.turn_on` (~3 s default so smart bulbs cleanly reboot).
  - `sbm_skip_if_recovered` (default `true`): skips power-cycle if missing bulbs recovered before the cycle starts.

### Reliability

- `zen71_node_status` (optional `zwave_js` `sensor`), `zen71_ping_button` (optional `zwave_js` `button`)
- `ping_attempts` (default `2`), `ping_timeout_s` (default `8`), `ping_retry_delay_s` (default `1`)
- ON hook only: `power_on_delay_ms` (default `250`), `availability_timeout_s` (default `10`), `settle_after_rejoin_ms` (default `750`)
- `recheck_enabled` (default `true`), `recheck_interval_s` (default `10`), `recheck_attempts` (default `6`), `recheck_only_if_any_missing` (default `true`)
- `verify_enabled` (default `true`), `verify_attempts` (default `3`), `verify_delay_ms` (default `600`)

### Notifications

- `notify_enabled` (default `true`), `notify_mode` (`persistent` | `notify` | `both`, default `persistent`), `notify_service` (default `''`), `notify_prefix` (default `WITB`)
- `notify_notification_id` (default `witb_zen71_switch_bulb_on` / `witb_zen71_switch_bulb_off`, made unique per switch automatically as `<default>_<zen71_switch object ID>`), `clear_status_notifications_on_success` (default `true`)
- Mobile notification tag: every `notify_service` call sends `data.tag: "witb-hook-<zen71_switch>"` (e.g. `witb-hook-switch.example_light_switch`) so newer alerts replace earlier ones for the same switch. `notify.mobile_app_*` accepts `data.tag`; non-mobile `notify.*` services that reject unknown `data` keys may fail if `notify_mode` is `notify` or `both`.
- Persistent notification IDs (v1.0.4+, ON & OFF hooks): the `_power` / `_device` / `_status` IDs share one base ID that is per-switch by default (e.g. `witb_zen71_switch_bulb_on_example_light_switch`) so rooms no longer overwrite each other's persistent notifications. A custom `notify_notification_id` is used unchanged.

## Power-Cycle Behaviour (ON Hook)

When `reset_power_if_unavailable` is enabled, at least one bulb in `check_lights` (or resolved `lights` when `check_lights` is empty) is `unavailable` or `unknown`, the ZEN71 device is OK (checked before and after Z-Wave ping: `zen71_node_status == 'alive'` when configured, plus `zen71_switch` and `smart_switch_mode_select` available — no cooldown record, reset event, or unlock occurs unless OK), and the reset cooldown has elapsed:

1. Records reset bookkeeping (`input_datetime.set_datetime` if `sbm_last_reset_helper` is an `input_datetime.*`, and fires `sbm_reset_event_type` — default `witb_switch_light_profile_sbm_reset` — with `event_data.switch_entity = zen71_switch`).
2. Calls `switch.turn_on` on `zen71_switch` to sync the reported state so unlocking Smart Switch Mode cannot drop the relay prematurely.
3. Selects `smart_switch_mode_unlocked_option` on `smart_switch_mode_select`.
4. Waits `sbm_toggle_delay_ms`, then calls `switch.turn_off` on `zen71_switch` to cut power to the bulbs.
5. Waits `power_off_duration_ms` (default `3000` ms, ~3 s dark period so smart bulbs cleanly reboot).
6. Calls `switch.turn_on` on `zen71_switch` to restore power, and waits `power_on_delay_ms`.
7. **Always** locks Smart Switch Mode (`switch.turn_on` immediately before selecting `smart_switch_mode_locked_option` on `smart_switch_mode_select`; `continue_on_error: true` on all cycle steps and no early `stop` in between ensure the final lock always runs and never locks the relay while off).
8. Checks `occupancy_entity` (if provided, an in-progress cycle finishes re-locking before stopping), then waits up to `availability_timeout_s` for missing bulbs to rejoin plus `settle_after_rejoin_ms`, before running `light.turn_on` on the resolved `lights`, verify retries, recheck loop, and notifications.

## Cooldown Package Pattern

To enforce the 10-minute (600 s) power-cycle cooldown across runs using a template timestamp sensor, configure each ZEN71 room by hand using [`witb_profile_package_template.yaml`](./witb_profile_package_template.yaml) as a starting point (`rooms.yaml` lists VZW31 rooms only as generator input, so it is not used for ZEN71 rooms):

- The template's IDs and sensor names are VZW31-named. For ZEN71 rooms, rename `vzw31` to `zen71` in the template sensor `unique_id`s (`<room>_zen71_last_sbm_reset`, `<room>_zen71_sbm_cooldown_active`, `<room>_zen71_sbm_cooldown_remaining`) and in the `sensor.<room>_zen71_last_sbm_reset` entity references inside the cooldown triggers and templates (and update the display names from `VZW31` to `ZEN71`). `input_number.<room>_sbm_cooldown_seconds` stays as is.
- Set the `witb_switch_light_profile_sbm_reset` event trigger's `event_data.switch_entity` filter to the room's ZEN71 `switch` entity (for example `switch.example_light_switch`, replacing the template's `light.*` placeholder) so resets in one room do not update other rooms' cooldown sensors on the shared Home Assistant event bus:

```yaml
- trigger:
    - platform: event
      event_type: witb_switch_light_profile_sbm_reset
      event_data:
        switch_entity: switch.example_light_switch
```

- Point the ON hook script's `sbm_last_reset_helper` to that room's last-reset timestamp sensor and `sbm_reset_cooldown_helper` to its `input_number` cooldown helper. (The OFF hook never power-cycles, so it does not require reset/cooldown helpers.)
