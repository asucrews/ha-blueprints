# CHANGELOG — HAIR Ceiling Fan Remote Sync

## v1.2.0 — 2026-12-22 — Multi-event light sync, brightness levels, and color stepping (#116)

- `light_power_event` now accepts multiple event entities (`multiple: true`, default `[]`), so remotes with a separate light power code per fan speed can list all variants. A single string entity ID still works.
- Added optional multi-entity event inputs `light_up_event`, `light_down_event`, and `light_color_event` (default `[]`), each with its own trigger disabled via `enabled:` when empty.
- Added optional `light_level_helper` / `light_color_helper` (`input_number`, guarded by `has_value()` and `is_number()`), `light_levels` (default `15`), and `light_colors` (default `3`). `light_up`/`light_down` step `light_level_helper` clamped to `1..light_levels`; `light_color` cycles `light_color_helper` `1 -> ... -> light_colors -> 1`.
- Light brightness/color tracking runs the same whether the light is currently on or off, and light presses never touch fan helpers.
- Added optional echo guard inputs `transmitter_entities` (`radio_frequency`, `multiple: true`, default `[]`) and `echo_guard_seconds` (`0`–`30` s, default `5`; `0` disables). When any listed transmitter's state parses as a timestamp within `echo_guard_seconds` of `now()`, toggle and step actions (`fan_power`, `fan_direction`, `light_power`, `light_up`, `light_down`, `light_color`) are skipped to ignore leaked RF echoes; `fan_speed_1`..`fan_speed_6` are not guarded, and `unknown`/`unavailable`/unparseable states do not block.
- Backward compatible: 1.1.0-style instances (and empty `transmitter_entities` or `echo_guard_seconds: 0`) load and behave unchanged.

## v1.1.0 — 2026-12-17 — Several power and direction events

- `fan_power_event` and `fan_direction_event` now accept several event entities (`multiple: true`, still required), for remotes that send a different Power and Direction code for each fan speed. Any listed power event toggles `fan_state_helper`; any listed direction event flips `fan_direction_helper`.
- Power and direction events never set speed, preset, or percentage (the speed the handheld carries in those codes is ignored); speed buttons 1-6 still resynchronize state, percentage, and preset.
- Backward compatible: a single entity still works, so existing instances load unchanged. No new inputs.
- Added `tests/hair_ceiling_fan_remote_sync_runtime.py` (offline HA automation-runtime checks).

## v1.0.1 — 2026-12-10 — Minimum Home Assistant 2026.12.1 (#56)

- Minimum Home Assistant version raised to 2026.12.1 (`min_version`). No behaviour change.

## v1.0.0

Initial release.

- Automation blueprint (`mode: queued`, `max: 20`, `max_exceeded: silent`) synchronizing ceiling fan and optional light helpers from HAIR handheld remote `event` entities on `single_press`.
- Supports 8 required fan button events (`fan_power`, `fan_speed_1`..`fan_speed_6`, `fan_direction`) and 4 required fan helpers (`fan_state_helper`, `fan_speed_percentage_helper`, `fan_speed_preset_helper`, `fan_direction_helper`).
- Optional light sync (`light_power_event` with `[]` default and `enabled:` trigger guard, plus `light_brightness_helper` toggled between `0` and `100`).
- Filters out `unavailable`/`unknown` transitions, attribute-only updates, reload restores, manual UI runs, and non-`single_press` events; never transmits RF.
