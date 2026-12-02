# WITB Lights Hook Scripts (VZW31-SN Profile)

This folder contains script blueprints used as ON/OFF hook implementations for WITB Actions when bulbs are behind an Inovelli VZW31-SN dimmer.

## Files

- `witb_lights_on_hook_vzw31sn.yaml`
- `witb_lights_off_hook_vzw31sn.yaml`
- `package_room_witb_profile_with_sbm_helpers.yaml` (optional helper package template)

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

Automations such as WITB+ Actions v3.1.0+ can override those inputs per call using the script's
optional `fields:`:

- **ON hook (`witb_lights_on_hook_vzw31sn.yaml`)**:
  - `lights` (optional, list of `light` entities): a non-empty list wins over the configured `lights` input; an empty list (`[]`), `none`, or `''` counts as not supplied, so the hook uses its configured `lights`.
  - `brightness_pct` (optional, integer percent 0–100): skips the `fixed` / `day_night` computation. The hook applies `| int(100)`, so fractions are truncated and a non-numeric value falls back to `100`.
  - `transition` (optional, number seconds): replaces configured `transition` input.
  - `is_night` (optional, boolean): overrides the night time-window check (used by `day_night` mode when `brightness_pct` is omitted, and in notifications).
  - `reason` (optional, text): caller branch label included in power-event notifications.
- **OFF hook (`witb_lights_off_hook_vzw31sn.yaml`)**:
  - `lights` (optional, list of `light` entities): a non-empty list wins over the configured `lights` input; an empty list (`[]`), `none`, or `''` counts as not supplied, so the hook uses its configured `lights`.
  - `transition` (optional, number seconds): replaces configured `transition` input.
  - `reason` (optional, text): caller branch label included in power-event notifications.

When any field is omitted (or `lights` is `[]`, `none`, or `''`), the script falls back to its configured blueprint inputs unchanged. When called from WITB+ Actions, however, users **must** still list the room's lights in WITB's `lights` input: WITB decides whether lights are on from its own `lights` input (`any_light_on`) and runs vacancy shutoff and `lights_off_script` only when one of those lights is `on`; otherwise vacancy shutoff is skipped.

Detailed field and input documentation is in:
- `docs/blueprints/witb_lights_on_hook_vzw31_sn.md`
- `docs/blueprints/witb_lights_off_hook_vzw31_sn.md`
- `docs/blueprints/witb_lights_hooks.md` (combined overview)
