# Changelog — WITB VZW31-SN Switch + Bulb Hook Profiles

Covers both hook scripts:
- `witb_lights_on_hook_profile_vzw31_sn_switch_bulb` — turns smart bulbs **ON**
- `witb_lights_off_hook_profile_vzw31_sn_switch_bulb` — turns smart bulbs **OFF**

---

## 2.5.0 — 2026-12-29 — Pause SBM writes while chosen entities are on

- **Both hooks (`witb_lights_on_hook_vzw31sn.yaml`, `witb_lights_off_hook_vzw31sn.yaml`)**: new optional input
  `sbm_pause_entities` (entity selector, multiple, default `[]`). While any listed entity is `on`, the hook
  skips every Smart Bulb Mode write: the "ensure enabled" parameter write and the whole reset toggle (both
  parameter writes, last-reset bookkeeping and the reset event). Light commands, pings and forced switch
  turn-on commands still run. The check is evaluated at each write point, not once at the start, so a hook
  that began before the entity turned on still skips the later writes. With the default empty list nothing
  changes.
- Versions: `witb_lights_off_hook_vzw31sn.yaml` 2.4.3 → 2.5.0; `witb_lights_on_hook_vzw31sn.yaml` 2.4.3 → 2.5.0.

---

## 2.4.3 — 2026-12-28 — Per-switch persistent notification IDs

- **Both hooks (`witb_lights_on_hook_vzw31sn.yaml`, `witb_lights_off_hook_vzw31sn.yaml`)**: the persistent
  notification IDs (`_power`, `_device`, `_status`) are now built from one per-switch base ID. When
  `notify_notification_id` is left at its default (or empty), the base becomes
  `<default>_<switch object ID>` (for example `witb_vzw31_sn_switch_bulb_on_example_light_switch`), so rooms
  no longer overwrite or dismiss each other's notifications. A custom `notify_notification_id` is still used
  unchanged. Existing instances need no input changes.
- Versions: `witb_lights_off_hook_vzw31sn.yaml` 2.4.2 → 2.4.3; `witb_lights_on_hook_vzw31sn.yaml` 2.4.2 → 2.4.3.

---

## 2.4.2 — 2026-12-14 — Don't abort on busy bulb light commands (#60, #63, #69)

- **Both hooks (`witb_lights_on_hook_vzw31sn.yaml`, `witb_lights_off_hook_vzw31sn.yaml`)**: added `continue_on_error: true` to every bulb `light.turn_on` / `light.turn_off` step, so a failed command when the device or Zigbee coordinator queue is busy no longer stops the hook; the existing verify loop retries, and Smart Bulb Mode recovery, recheck, and notifications continue normally.
- Versions: `witb_lights_off_hook_vzw31sn.yaml` 2.4.1 → 2.4.2; `witb_lights_on_hook_vzw31sn.yaml` 2.4.1 → 2.4.2.

---

## 2.4.1 — 2026-12-10 — Minimum Home Assistant 2026.12.1 (#56)

- Minimum Home Assistant version raised to 2026.12.1 (`min_version`). No behaviour change.
- Versions: `witb_lights_off_hook_vzw31sn.yaml` 2.4.0 → 2.4.1; `witb_lights_on_hook_vzw31sn.yaml` 2.4.0 → 2.4.1.

---

## Unreleased

- source_url fixed (metadata only; no behaviour or version change).
- **Package template (`witb_profile_package_template.yaml`)**: added `event_data: switch_entity: light.room_slug_light_switch`
  filter to the `witb_switch_light_profile_sbm_reset` event trigger so one room's SBM reset does not update other rooms'
  cooldown/last-reset sensors on the shared Home Assistant event bus.

## v2.4.0 (ON & OFF hooks) — 2026-12-03 — `check_lights` support and per-switch mobile notification tag

### Added

- **Both hooks (`witb_lights_on_hook_vzw31sn.yaml`, `witb_lights_off_hook_vzw31sn.yaml`)**:
  - New optional `check_lights` input (`entity` list, `light` domain, `multiple: true`, default `[]`): individual bulbs used for every availability, missing-bulb recovery / SBM reset, verify, recheck, and notification decision, falling back to the resolved `lights` when empty (backward-compatible). Set `check_lights` to the member bulbs whenever `lights` is a ZHA/HA light group (since a group stays available while any member is reachable), so any single missing or unverified bulb triggers recovery and alerts while commands still target the resolved `lights` (recheck retries for missing bulbs may target the individual recovered bulbs).
  - Added `data.tag: "witb-hook-<vzw31_entity>"` (for example `witb-hook-light.example_light_switch`) to every `notify_service` call so newer phone notifications replace older ones for the same switch instead of stacking during a persistent fault. Persistent notifications (`persistent_notification.create` / `dismiss`) are unchanged. (`notify.mobile_app_*` accepts `data.tag`; a non-mobile `notify.*` service that rejects unknown `data` keys may error if `notify_mode` is `notify` or `both`.)

### Fixed

- **OFF hook (`witb_lights_off_hook_vzw31sn.yaml`)**:
  - Fixed the recheck loop condition and retry filter so the bounded loop continues while any tracked bulb in `_lights_to_recover` is still `unavailable`/`unknown`/`''` or `'on'`, and each pass calls `light.turn_off` only on tracked bulbs that have recovered and report `'on'` (mirroring `witb_lights_off_hook_zen71.yaml`).

## v2.3.1 (ON hook) — 2026-12-01 — ON hook: unconditional occupancy guards, drop `_had_wait`

### Changed

- **ON hook (`witb_lights_on_hook_vzw31sn.yaml`)**:
  - Made every occupancy guard unconditional whenever `occupancy_entity` is set (`states(_occupancy_entity) != 'on'` → skip and stop), including the guard before the first `light.turn_on` and the pre-/post-toggle forced switch `turn_on` commands (verify retries and the recheck loop were already unconditional).
  - Removed `_had_wait` and all of its updates; the HA `2025.4.0+` nested-variable scoping dependency is gone (`homeassistant.min_version` stays `2025.4.0`).
  - Kept the Smart Bulb Mode parameter writes (`0 -> 1`) and reset bookkeeping (`sbm_last_reset_helper` / `sbm_reset_event_type`) ahead of the post-reset guards so an in-progress SBM reset still completes and records cooldown tracking.
  - When `occupancy_entity` is omitted or empty, behavior is unchanged from `v2.2.0`/`v2.3.0`.
- Updated `README_witb_lights_hooks_vzw31sn_v1.md` and the docs pages (`witb_lights_on_hook_vzw31_sn.md`,
  `witb_lights_hooks.md`, `docs/blueprints/README.md`).

## v2.3.0 (OFF hook) — 2026-12-01 — OFF hook: vacancy OFF yields to re-entry (`occupancy_entity`)

### Added

- **OFF hook (`witb_lights_off_hook_vzw31sn.yaml`)**:
  - New optional `occupancy_entity` field (`entity` selector for `binary_sensor` or `input_boolean`).
  - Unconditional occupancy recheck guard before every bulb `light.turn_off` command (first `light.turn_off` on
    available bulbs, verify retries, post-reset `light.turn_off`, and recheck loop) and every forced switch
    `turn_on` command (pre-toggle and post-toggle during SBM reset): when `occupancy_entity` is set and its
    state is `'on'`, skips the light command and stops the script.
  - An in-progress Smart Bulb Mode parameter toggle (`0 -> 1`) finishes both parameter writes and records its
    reset bookkeeping ahead of the post-reset guards so the switch is left with Smart Bulb Mode enabled and
    cooldown tracking is recorded before guarding any subsequent light command.
  - When `occupancy_entity` is omitted or empty (such as standalone or dimmer calls), behavior is
    unchanged from `v2.2.0`.
- Updated `README_witb_lights_hooks_vzw31sn_v1.md` and the docs pages (`witb_lights_off_hook_vzw31_sn.md`,
  `witb_lights_hooks.md`, `docs/blueprints/README.md`).

### Changed

- **OFF hook (`witb_lights_off_hook_vzw31sn.yaml`)**:
  - Kept `homeassistant.min_version` at `2025.4.0` without `_had_wait` (the nested-variable scoping dependency
    is gone).
  - Moved SBM reset bookkeeping (`sbm_last_reset_helper` timestamp update and `sbm_reset_event_type`
    event) to run immediately after the SBM-on `set_config_parameter` call, before the post-reset occupancy
    guards and forced switch `turn_on`, so a run stopped by a post-reset guard still records the reset for
    cooldown tracking.

## v2.3.0 (ON hook) — 2026-12-01 — ON hook: occupancy recheck before delayed light commands

*(OFF hook updated to `v2.3.0` separately above.)*

### Added

- **ON hook (`witb_lights_on_hook_vzw31sn.yaml`)**:
  - New optional `occupancy_entity` field (`entity` selector for `binary_sensor` or `input_boolean`).
  - Occupancy recheck guard before delayed `light.turn_on` commands (after a Z-Wave ping wait,
    Smart Bulb Mode toggle/availability/settle waits, verify/retry loop, or recheck interval delay):
    when `occupancy_entity` is set and its state is not `'on'`, skips the light command and stops
    the script.
  - The immediate first `light.turn_on` on the normal reachable path is unguarded, and an
    in-progress Smart Bulb Mode parameter toggle (`0 -> 1`) always finishes its parameter writes so
    the switch is left with Smart Bulb Mode enabled before guarding any subsequent light command.
  - When `occupancy_entity` is omitted or empty, behavior is unchanged from `v2.2.0`.
- Updated `README_witb_lights_hooks_vzw31sn_v1.md` and the docs pages (`witb_lights_on_hook_vzw31_sn.md`,
  `witb_lights_hooks.md`, `docs/blueprints/README.md`).

### Changed

- **ON hook (`witb_lights_on_hook_vzw31sn.yaml`)**:
  - Raised `homeassistant.min_version` to `2025.4.0`: `_had_wait` relies on HA 2025.4+ variable scoping,
    where a `variables:` action inside a nested block updates the outer variable. Users on older Home
    Assistant versions should stay on `v2.2.0`.
  - Moved SBM reset bookkeeping (`sbm_last_reset_helper` timestamp update and `sbm_reset_event_type`
    event) to run immediately after the SBM-on `set_config_parameter` call and `_had_wait` update,
    before the occupancy guard and forced switch `turn_on`, so a run stopped by the occupancy guard
    still records the reset for cooldown tracking.

## v2.2.0 — 2026-12-01 — Optional caller payload fields

### Added

- Top-level `fields:` declarations on both script blueprints (all fields optional, no defaults):
  - **ON hook**: `lights` (entity selector, `light`, multiple), `brightness_pct` (number 0–100),
    `transition` (number, seconds), `is_night` (boolean), `reason` (text).
  - **OFF hook**: `lights` (entity selector, `light`, multiple), `transition` (number, seconds),
    `reason` (text).

### Changed

- Updated effective-value resolution (`_lights`, `_transition`, `_is_night_effective`,
  `_brightness_pct`) to check `is defined` / `is not none` / `!= ''` rather than Jinja's truthy
  `default(..., true)` filter:
  - Passed `transition: 0` and `brightness_pct: 0` now win over blueprint inputs instead of being
    treated as falsy.
  - Passed `brightness_pct` is converted to an integer percent (`| int(100)`, fractions truncated, non-numeric → `100`) and skips the `fixed` / `day_night` computation.
  - Passed `is_night` feeds `_is_night_effective` (and day/night brightness when `brightness_pct`
    is omitted) and notification context.
  - Passed `lights` (non-empty) replaces the configured `lights` input.
  - When a field is omitted, existing input and schedule behavior is unchanged.
- Updated version README and docs pages to accurately describe the `fields:` contract.

---

## v2.1.1

### Lights ON Hook

**Bug Fixes**
- Added missing `brightness_mode` input (`fixed` / `day_night`) — previously the fixed brightness
  path was silently unreachable, always falling through to day/night logic.
- `homeassistant.event` on SBM reset now only fires when the helper is *not* an `input_datetime`.
  Previously it fired unconditionally, causing double-updates when an `input_datetime` helper was
  configured.

**Improvements**
- Added `recheck_only_if_any_missing` input to match the OFF hook — the recheck loop can now be
  limited to only run when bulbs are actually unavailable after the initial command.
- Verify loop now exits early as soon as all lights confirm on, rather than always running the full
  `verify_attempts` count.
- `_ensure_sbm` Z-Wave write is now skipped when an SBM reset was just performed, avoiding a
  redundant `set_config_parameter` call on every power reset.
- Success cleanup now dismisses all three notification IDs (status, power, device) instead of only
  status, so transient alerts clear automatically when issues resolve.
- Removed dead `_brightness_pct` and `_notify_id_base` variables that were computed but never used.

---

### Lights OFF Hook

**Bug Fixes**
- `sbm_skip_if_recovered` is now honoured before the SBM reset — the script re-checks bulb
  availability immediately before toggling and skips the reset if they recovered on their own.
  Previously this input existed in the OFF hook but had no effect.
- Full SBM reset sequence (force ON → toggle OFF → toggle ON → force ON → event → wait → settle →
  turn off recovered bulbs) is now correctly wrapped inside the `sbm_skip_if_recovered` guard,
  matching the ON hook's pattern.
- `transition` data was misaligned outside the `light.turn_off` action after the SBM reset — it is
  now correctly nested inside the action, so recovered bulbs turn off with the configured fade.

**Improvements**
- Verify loop now exits early as soon as all lights confirm off, rather than always running the full
  `verify_attempts` count.
- `_ensure_sbm` Z-Wave write is now skipped when an SBM reset was just performed, avoiding a
  redundant `set_config_parameter` call on every power reset.
- Success cleanup now dismisses all three notification IDs (status, power, device) instead of only
  status, so transient alerts clear automatically when issues resolve.
- Removed dead `_notify_id_base` variable that was computed but never used.

---

## v2.1

**Both hooks**
- Refactored to use blueprint `input:` sections with logical groupings: Core, Smart Bulb Mode,
  Reliability, Notifications, Local Protection. ON hook adds a Brightness section.
- All settings are now configurable from the blueprint UI — no need to modify WITB or WITB Actions
  automations to change behaviour.

---

## v1.9

**Both hooks**
- Added verify + retry loop for command reliability — handles bulbs that miss the initial ON/OFF.
- Safer SBM reset: forces the switch output ON before and after toggling Parameter 52 to ensure
  bulbs receive power throughout the cycle.
- Optional SBM reset cooldown via `input_datetime` helper or template timestamp sensor — prevents
  rapid repeated resets during instability.
- Fires a custom event for template trackers when an SBM reset occurs, so external blueprints can
  react or log the event.
- Optional local protection enforcement via a Z-Wave JS select entity — prevents the wall paddle
  from cutting power or changing level while automation is in control.
- Notification hygiene: all notifications use a persistent `notification_id` so repeated triggers
  update the existing notification instead of creating duplicates.
