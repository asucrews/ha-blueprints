# Changelog — WITB Zooz ZEN71 Switch + Bulb Hook Profiles

Covers both hook scripts:
- `witb_lights_on_hook_zen71.yaml` (`WITB Lights ON Hook (Profile: ZEN71 Switch + Bulb) v1.1.0`) — turns smart bulbs **ON**
- `witb_lights_off_hook_zen71.yaml` (`WITB Lights OFF Hook (Profile: ZEN71 Switch + Bulb) v1.1.0`) — turns smart bulbs **OFF**

---

## v1.1.0 — 2026-12-29 — Pause SBM writes while chosen entities are on

- **Both hooks (`witb_lights_on_hook_zen71.yaml`, `witb_lights_off_hook_zen71.yaml`)**: new optional input
  `sbm_pause_entities` (entity selector, multiple, default `[]`). While any listed entity is `on`, the hook
  skips every Smart Switch Mode write: the "ensure locked" step (its `switch.turn_on` and
  `select.select_option`) and, in the ON hook, the whole power-cycle reset (mode toggle, switch off/on,
  reset bookkeeping and event). Light commands and pings still run. The check is evaluated at each write
  point, not once at the start. With the default empty list nothing changes.
- Versions: `witb_lights_on_hook_zen71.yaml` 1.0.4 → 1.1.0; `witb_lights_off_hook_zen71.yaml` 1.0.4 → 1.1.0.

---

## v1.0.4 — 2026-12-28 — Per-switch persistent notification IDs

- **Both hooks (`witb_lights_on_hook_zen71.yaml`, `witb_lights_off_hook_zen71.yaml`)**: the persistent
  notification IDs (`_power`, `_device`, `_status`) are now built from one per-switch base ID. When
  `notify_notification_id` is left at its default (or empty), the base becomes
  `<default>_<switch object ID>` (for example `witb_zen71_switch_bulb_on_example_light_switch`), so rooms
  no longer overwrite or dismiss each other's notifications. A custom `notify_notification_id` is still used
  unchanged. Existing instances need no input changes.
- Versions: `witb_lights_off_hook_zen71.yaml` 1.0.3 → 1.0.4; `witb_lights_on_hook_zen71.yaml` 1.0.3 → 1.0.4.

---

## v1.0.3 — 2026-12-14 — Don't abort on busy bulb light commands (#60, #63, #69)

- **Both hooks (`witb_lights_on_hook_zen71.yaml`, `witb_lights_off_hook_zen71.yaml`)**: added `continue_on_error: true` to every bulb `light.turn_on` / `light.turn_off` step, so a failed command when the device or Zigbee coordinator queue is busy no longer stops the hook; the existing verify loop retries, and recovery, recheck, and notifications continue normally.
- Versions: `witb_lights_off_hook_zen71.yaml` 1.0.2 → 1.0.3; `witb_lights_on_hook_zen71.yaml` 1.0.2 → 1.0.3.

---

## v1.0.2 — 2026-12-10 — Minimum Home Assistant 2026.12.1 (#56)

- Minimum Home Assistant version raised to 2026.12.1 (`min_version`). No behaviour change.
- Versions: `witb_lights_off_hook_zen71.yaml` 1.0.1 → 1.0.2; `witb_lights_on_hook_zen71.yaml` 1.0.1 → 1.0.2.

---

## v1.0.1 — 2026-12-03 — Per-switch mobile notification tag

### Changed

- **Both hooks (`witb_lights_on_hook_zen71.yaml`, `witb_lights_off_hook_zen71.yaml`)**:
  - Added `data.tag: "witb-hook-<zen71_switch>"` (for example `witb-hook-switch.example_light_switch`) to every `notify_service` call so newer phone notifications replace older ones for the same switch instead of stacking during a persistent fault.
  - Persistent notifications (`persistent_notification.create` / `dismiss`) are unchanged.
  - Note: `notify.mobile_app_*` services accept `data.tag`; a non-mobile `notify.*` service that rejects unknown `data` keys may error if `notify_mode` is `notify` or `both`.

## v1.0.0 — 2026-12-03 — Initial Zooz ZEN71 switch + smart-bulb hook pair

Derived from the VZW31-SN hook pair (`witb_lights_on_hook_vzw31sn.yaml` v2.3.1 and `witb_lights_off_hook_vzw31sn.yaml` v2.3.0), adapted for Zooz ZEN71 Z-Wave switches running in Smart Switch Mode (`Local and Z-Wave control disabled`) where the relay remains locked ON and wall paddles send scene events.

### Added

- **Both hooks (`witb_lights_on_hook_zen71.yaml`, `witb_lights_off_hook_zen71.yaml`)**:
  - `homeassistant.min_version: 2025.4.0`.
  - Hardware inputs replacing VZW31-SN parameter/local-protection inputs:
    - `zen71_switch` (`switch` entity, `zwave_js` integration)
    - `smart_switch_mode_select` (`select` entity)
    - `ensure_smart_switch_mode` (boolean, default `true`): runs `switch.turn_on` immediately before selecting `smart_switch_mode_locked_option` via `select.select_option` whenever the node/entities are OK and the select entity is not already on that option (no raw Z-Wave configuration parameter writes), so no path can lock the relay while off.
    - `smart_switch_mode_locked_option` (default `'Local and Z-Wave control disabled'`)
    - `check_lights` (optional `light` entity list, default `[]`): individual bulbs used for every availability, missing-bulb recovery, verify, recheck, and notification decision (falling back to resolved `lights` when empty). A ZHA/HA light group stays available while any member is, so setting `check_lights` to the group's member bulbs ensures any single missing bulb triggers recovery and notifications while commands still target the resolved `lights` (recheck retries for missing bulbs may target the individual recovered bulbs).
    - `zen71_node_status` and `zen71_ping_button` for Z-Wave health check and ping recovery.
  - Health checks evaluate Z-Wave `node_status` (`== 'alive'` only when `zen71_node_status` is configured; `unknown`/`unavailable`/`dead`/`asleep` are all treated as not OK, checked before and after ping; entity availability alone when omitted) plus availability of `zen71_switch` and `smart_switch_mode_select`, and **never** gate on the ZEN71 switch entity's `'on'`/`'off'` state (which reflects paddle state rather than bulb power).
  - Full caller payload `fields:` contract compatible with WITB+ Actions v3.1.0+/v3.2.0+/v3.3.0+:
    - `lights` (non-empty list overrides configured `lights`; `[]`, `none`, or `''` falls back to configured `lights`), `transition`, `reason`, and unconditional `occupancy_entity` guard.
    - ON hook also accepts `brightness_pct` (integer percent via `| int(100)`) and `is_night`.
  - Z-Wave ping recovery, verify/retry loop, recheck loop for unavailable bulbs, and diagnostic persistent/mobile notifications with automatic cleanup on success.
- **ON hook (`witb_lights_on_hook_zen71.yaml`)**:
  - `mode: queued` (`max: 2`, `max_exceeded: silent`) instead of `mode: restart`: prevents a repeat ON trigger from restarting the script between unlocking Smart Switch Mode and re-locking it, which would leave the ZEN71 unlocked and allow a paddle press to cut bulb power. A second ON call waits for the running call to finish; a third is dropped silently.
  - `smart_switch_mode_unlocked_option` (default `'Local and Z-Wave control enabled'`) and power-cycle recovery inputs (`reset_power_if_unavailable`, `sbm_last_reset_helper`, `sbm_reset_event_type`, `sbm_reset_cooldown_s`, `sbm_reset_cooldown_helper`, `sbm_toggle_delay_ms`, `power_off_duration_ms` default `3000`, `sbm_skip_if_recovered`, `power_on_delay_ms`, `availability_timeout_s`, `settle_after_rejoin_ms`).
  - Power-cycle recovery sequence when any bulb in `check_lights` (or resolved `lights`) is unavailable/unknown, the ZEN71 node/entities are OK (`node_status == 'alive'` if configured, checked before and after ping — no cooldown record, reset event, or unlock occurs unless OK), and cooldown has elapsed:
    1. Updates `sbm_last_reset_helper` (when `input_datetime.*`) and fires `sbm_reset_event_type` (default `witb_switch_light_profile_sbm_reset`) with `switch_entity` set to `zen71_switch`.
    2. Runs `switch.turn_on` on `zen71_switch` to sync reported state before unlocking.
    3. Selects `smart_switch_mode_unlocked_option`.
    4. Waits `sbm_toggle_delay_ms`, runs `switch.turn_off` on `zen71_switch`, and waits `power_off_duration_ms` (default `3000` ms, ~3 s dark period so smart bulbs cleanly reboot).
    5. Runs `switch.turn_on` on `zen71_switch` and waits `power_on_delay_ms`.
    6. **Always** locks Smart Switch Mode (`switch.turn_on` immediately before selecting `smart_switch_mode_locked_option`; `continue_on_error: true` on cycle steps and no early `stop` in between ensure the final lock always runs and never locks the relay while off).
    7. Applies the `occupancy_entity` guard after re-locking (so an in-progress cycle finishes re-locking before stopping), then waits for bulbs to recover (`availability_timeout_s` + `settle_after_rejoin_ms`) and proceeds with turn-on / verify / recheck / notify.
- **OFF hook (`witb_lights_off_hook_zen71.yaml`)**:
  - `mode: restart` (kept because the OFF hook has no Smart Switch Mode unlock window; its ensure-locked step runs `switch.turn_on` immediately before selecting `smart_switch_mode_locked_option`, so if it overlaps an ON power-cycle it safely ends the dark period early and re-locks).
  - Turns off reachable resolved `lights` with configured/payload `transition`, ensures Smart Switch Mode is locked (with `switch.turn_on` first), pings Z-Wave if unreachable when `ensure_smart_switch_mode` is enabled, runs verify/recheck loops against `check_lights` (polling unavailable bulbs and turning off any that return `'on'`), and never power-cycles the relay.
- **Package & generator notes**:
  - `rooms.yaml` lists VZW31 rooms only (generator input); ZEN71 rooms are configured by hand. When adapting `witb_profile_package_template.yaml` for a ZEN71 room, rename `vzw31` -> `zen71` in the template sensor IDs/references and set `event_data.switch_entity` to the ZEN71 `switch` entity.
