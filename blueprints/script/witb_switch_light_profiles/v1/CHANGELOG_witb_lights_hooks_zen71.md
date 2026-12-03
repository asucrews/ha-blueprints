# Changelog — WITB Zooz ZEN71 Switch + Bulb Hook Profiles

Covers both hook scripts:
- `witb_lights_on_hook_zen71.yaml` (`WITB Lights ON Hook (Profile: ZEN71 Switch + Bulb) v1.0.0`) — turns smart bulbs **ON**
- `witb_lights_off_hook_zen71.yaml` (`WITB Lights OFF Hook (Profile: ZEN71 Switch + Bulb) v1.0.0`) — turns smart bulbs **OFF**

---

## v1.0.0 — 2026-12-03 — Initial Zooz ZEN71 switch + smart-bulb hook pair

Derived from the VZW31-SN hook pair (`witb_lights_on_hook_vzw31sn.yaml` v2.3.1 and `witb_lights_off_hook_vzw31sn.yaml` v2.3.0), adapted for Zooz ZEN71 Z-Wave switches running in Smart Switch Mode (`Local and Z-Wave control disabled`) where the relay remains locked ON and wall paddles send scene events.

### Added

- **Both hooks (`witb_lights_on_hook_zen71.yaml`, `witb_lights_off_hook_zen71.yaml`)**:
  - `homeassistant.min_version: 2025.4.0`.
  - Hardware inputs replacing VZW31-SN parameter/local-protection inputs:
    - `zen71_switch` (`switch` entity, `zwave_js` integration)
    - `smart_switch_mode_select` (`select` entity)
    - `ensure_smart_switch_mode` (boolean, default `true`): selects `smart_switch_mode_locked_option` via `select.select_option` whenever the select entity is available and not already on that option (no raw Z-Wave configuration parameter writes).
    - `smart_switch_mode_locked_option` (default `'Local and Z-Wave control disabled'`)
    - `zen71_node_status` and `zen71_ping_button` for Z-Wave health check and ping recovery.
  - Health checks evaluate Z-Wave `node_status` (`!= 'dead'`) plus availability of `zen71_switch` and `smart_switch_mode_select`, and **never** gate on the ZEN71 switch entity's `'on'`/`'off'` state (which reflects paddle state rather than bulb power).
  - Full caller payload `fields:` contract compatible with WITB+ Actions v3.1.0+/v3.2.0+/v3.3.0+:
    - `lights` (non-empty list overrides configured `lights`; `[]`, `none`, or `''` falls back to configured `lights`), `transition`, `reason`, and unconditional `occupancy_entity` guard.
    - ON hook also accepts `brightness_pct` (integer percent via `| int(100)`) and `is_night`.
  - Z-Wave ping recovery, verify/retry loop, recheck loop for unavailable bulbs, and diagnostic persistent/mobile notifications with automatic cleanup on success.
- **ON hook (`witb_lights_on_hook_zen71.yaml`)**:
  - `mode: queued` (`max: 2`, `max_exceeded: silent`) instead of `mode: restart`: prevents a repeat ON trigger from restarting the script between unlocking Smart Switch Mode and re-locking it, which would leave the ZEN71 unlocked and allow a paddle press to cut bulb power. A second ON call waits for the running call to finish; a third is dropped silently.
  - `smart_switch_mode_unlocked_option` (default `'Local and Z-Wave control enabled'`) and power-cycle recovery inputs (`reset_power_if_unavailable`, `sbm_last_reset_helper`, `sbm_reset_event_type`, `sbm_reset_cooldown_s`, `sbm_reset_cooldown_helper`, `sbm_toggle_delay_ms`, `sbm_skip_if_recovered`, `power_on_delay_ms`, `availability_timeout_s`, `settle_after_rejoin_ms`).
  - Power-cycle recovery sequence when any target bulb is unavailable/unknown, the ZEN71 node is reachable, and cooldown has elapsed:
    1. Updates `sbm_last_reset_helper` (when `input_datetime.*`) and fires `sbm_reset_event_type` (default `witb_switch_light_profile_sbm_reset`) with `switch_entity` set to `zen71_switch`.
    2. Runs `switch.turn_on` on `zen71_switch` to sync reported state before unlocking.
    3. Selects `smart_switch_mode_unlocked_option`.
    4. Waits `sbm_toggle_delay_ms`, runs `switch.turn_on` on `zen71_switch`, and waits `power_on_delay_ms`.
    5. Always re-selects `smart_switch_mode_locked_option` (with `continue_on_error: true` on all cycle steps so re-locking always runs even if an earlier step failed).
    6. Applies the `occupancy_entity` guard after re-locking (so an in-progress cycle finishes re-locking before stopping), then waits for bulbs to recover (`availability_timeout_s` + `settle_after_rejoin_ms`) and proceeds with turn-on / verify / recheck / notify.
- **OFF hook (`witb_lights_off_hook_zen71.yaml`)**:
  - `mode: restart` (kept because the OFF hook has no Smart Switch Mode unlock window; its ensure-locked step also re-locks the mode if anything was left unlocked).
  - Turns off reachable bulbs with configured/payload `transition`, ensures Smart Switch Mode is locked, pings Z-Wave if unreachable when `ensure_smart_switch_mode` is enabled, runs verify/recheck loops (polling unavailable bulbs and turning off any that return `'on'`), and never power-cycles the relay.
- **Package & generator notes**:
  - `rooms.yaml` lists VZW31 rooms only (generator input); ZEN71 rooms are configured by hand. When adapting `witb_profile_package_template.yaml` for a ZEN71 room, rename `vzw31` -> `zen71` in the template sensor IDs/references and set `event_data.switch_entity` to the ZEN71 `switch` entity.
