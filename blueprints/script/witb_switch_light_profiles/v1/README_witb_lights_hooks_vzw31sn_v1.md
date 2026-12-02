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

## Usage Model

Create script instances from these script blueprints (v2.2.0+), configuring the room's VZW31-SN
device and fallback `lights` / `transition` / `brightness_*` inputs so the scripts also work
stand-alone (for example from a wall dimmer automation).

Automations such as WITB+ Actions v3.1.0+ (v3.2.0+ for ON `occupancy_entity`, v3.3.0+ for OFF `occupancy_entity`) can override those
inputs per call using the script's optional `fields:`:

- **ON hook (`witb_lights_on_hook_vzw31sn.yaml`, v2.3.0, min HA `2025.4.0`)**:
  - *Home Assistant minimum*: `v2.3.0` requires Home Assistant `2025.4.0+` because `_had_wait` relies on 2025.4 variable scoping (where a `variables:` step inside a nested block updates the outer variable). Users on older Home Assistant versions should stay on `v2.2.0`.
  - `lights` (optional, list of `light` entities): a non-empty list wins over the configured `lights` input; an empty list (`[]`), `none`, or `''` counts as not supplied, so the hook uses its configured `lights`.
  - `brightness_pct` (optional, integer percent 0–100): skips the `fixed` / `day_night` computation. The hook applies `| int(100)`, so fractions are truncated and a non-numeric value falls back to `100`.
  - `transition` (optional, number seconds): replaces configured `transition` input.
  - `is_night` (optional, boolean): overrides the night time-window check (used by `day_night` mode when `brightness_pct` is omitted, and in notifications).
  - `reason` (optional, text): caller branch label included in power-event notifications.
  - `occupancy_entity` (optional, `binary_sensor` or `input_boolean`, v2.3.0+): when set, before any light command (`light.turn_on` on bulbs or forced switch `turn_on`) that runs after a wait, delay, availability wait, or recheck loop, if the entity's state is not `'on'` the light command is skipped and the script stops. The immediate first `turn_on` on the normal reachable path is never blocked, and an in-progress Smart Bulb Mode parameter toggle (`0 -> 1`) always finishes both parameter writes before the guard can stop subsequent light commands.
- **OFF hook (`witb_lights_off_hook_vzw31sn.yaml`, v2.3.0, min HA `2025.4.0`)**:
  - *Home Assistant minimum*: `v2.3.0` requires Home Assistant `2025.4.0+` because `_had_wait` relies on 2025.4 variable scoping (where a `variables:` step inside a nested block updates the outer variable). Users on older Home Assistant versions should stay on `v2.2.0`.
  - `lights` (optional, list of `light` entities): a non-empty list wins over the configured `lights` input; an empty list (`[]`), `none`, or `''` counts as not supplied, so the hook uses its configured `lights`.
  - `transition` (optional, number seconds): replaces configured `transition` input.
  - `reason` (optional, text): caller branch label included in power-event notifications.
  - `occupancy_entity` (optional, `binary_sensor` or `input_boolean`, v2.3.0+): when set, bulb `light.turn_off` commands (the first `light.turn_off` on available bulbs, verify retries, and the recheck loop unconditionally; post-reset `light.turn_off` after a wait/delay) and delayed forced switch `turn_on` commands (after a wait/delay) are skipped and the script stops if the entity's state is `'on'`. (Guarding the first `light.turn_off` unconditionally prevents a stale OFF from acting after re-entry while the default SBM path waits on `zwave_js.set_config_parameter`; calls that omit `occupancy_entity`, such as standalone or dimmer calls, are unchanged.) An in-progress Smart Bulb Mode parameter toggle (`0 -> 1`) always finishes both parameter writes and records its reset bookkeeping before the guard can stop subsequent light commands.

When any field is omitted (or `lights` is `[]`, `none`, or `''`), the script falls back to its configured blueprint inputs unchanged.

> **WITB+ Actions note:** When called from WITB+ Actions, users **must** still list the room's lights in WITB's `lights` input to start the normal vacancy shutoff, because the initial vacancy-off decision uses `any_light_on` from that list (otherwise `any_light_on` is `false` and the normal vacancy shutoff is skipped). Other paths can still call `lights_off_script`: the verify retry (`verify_retry`), including when a tracked light is `unknown` or `unavailable`, and startup cleanup (`startup_cleanup`), based on the `auto_tag_lights` auto-tag.

Detailed field and input documentation is in:
- `docs/blueprints/witb_lights_on_hook_vzw31_sn.md`
- `docs/blueprints/witb_lights_off_hook_vzw31_sn.md`
- `docs/blueprints/witb_lights_hooks.md` (combined overview)
