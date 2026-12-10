# CHANGELOG — HAIR Ceiling Fan Remote Sync

## v1.0.1 — 2026-12-10 — Minimum Home Assistant 2026.12.1 (#56)

- Minimum Home Assistant version raised to 2026.12.1 (`min_version`). No behaviour change.

## v1.0.0

Initial release.

- Automation blueprint (`mode: queued`, `max: 20`, `max_exceeded: silent`) synchronizing ceiling fan and optional light helpers from HAIR handheld remote `event` entities on `single_press`.
- Supports 8 required fan button events (`fan_power`, `fan_speed_1`..`fan_speed_6`, `fan_direction`) and 4 required fan helpers (`fan_state_helper`, `fan_speed_percentage_helper`, `fan_speed_preset_helper`, `fan_direction_helper`).
- Optional light sync (`light_power_event` with `[]` default and `enabled:` trigger guard, plus `light_brightness_helper` toggled between `0` and `100`).
- Filters out `unavailable`/`unknown` transitions, attribute-only updates, reload restores, manual UI runs, and non-`single_press` events; never transmits RF.
