# HAIR Ceiling Fan Remote Sync (v1.2.0)

Automation blueprint (`domain: automation`) that keeps template ceiling fan and fan-light helper entities synchronized with physical handheld remote presses reported as HAIR `event` entities.

## Files

- [`hair_ceiling_fan_remote_sync.yaml`](hair_ceiling_fan_remote_sync.yaml) (`v1.2.0`, min HA `2026.12.1`)
- [`CHANGELOG_hair_ceiling_fan_remote_sync.md`](CHANGELOG_hair_ceiling_fan_remote_sync.md)

## How It Works

1. Triggers on state changes (`not_from: unavailable`, `not_to: [unavailable, unknown]`) for the fan button `event` entities (power and direction accept several entities, for remotes with a separate code per fan speed) and optional light button `event` lists (`light_power_event`, `light_up_event`, `light_down_event`, `light_color_event`, each disabled via `enabled:` when empty).
2. Condition rejects attribute-only updates, startup restores, manual UI runs, and any event whose `event_type` attribute is not `'single_press'`.
3. Dispatches by `trigger.id`:
   - `fan_power` (any listed power event): toggles `fan_state_helper` when `has_value(fan_state_helper)`; never sets speed, preset, or percentage.
   - `fan_speed_1`..`fan_speed_6`: turns on `fan_state_helper`, sets `fan_speed_percentage_helper` to `(speed * 100 / 6) | int`, and selects `speed | string` on `fan_speed_preset_helper`.
   - `fan_direction` (any listed direction event): toggles `fan_direction_helper` between `'forward'` and `'reverse'` when its current state is valid; never sets speed.
   - `light_power` (any listed light power event): toggles `light_brightness_helper` between `0` and `100` when configured, valid, and numeric.
   - `light_up` / `light_down` (any listed up/down event): steps `light_level_helper` by `+1` / `-1`, clamped to `1..light_levels` (default `15`), whether the light is on or off. Never touches fan helpers.
   - `light_color` (any listed color event): cycles `light_color_helper` forward `1 -> ... -> light_colors -> 1` (default `3`), whether the light is on or off. Never touches fan helpers.
4. Optional echo guard (`transmitter_entities`, `echo_guard_seconds`, default `5` s, `0` disables): skips the toggle and step branches (`fan_power`, `fan_direction`, `light_power`, `light_up`, `light_down`, `light_color`) when any listed `radio_frequency` transmitter's state parses as a timestamp within `echo_guard_seconds` of `now()`; `fan_speed_1`..`fan_speed_6` are not guarded, and `unknown`/`unavailable`/unparseable states do not block.
5. Never sends RF commands.

## Standards Notes

- `mode: queued` (`max: 20`, `max_exceeded: silent`): preserves the order of rapid handheld remote presses without dropping or racing helper updates.
- Controls & Gating (`automation_override`, `blocking_entities`, `extra_conditions`, `respect_others`) are omitted because this automation only keeps helper state in sync with physical handheld remote presses and never sends RF or commands physical devices.
