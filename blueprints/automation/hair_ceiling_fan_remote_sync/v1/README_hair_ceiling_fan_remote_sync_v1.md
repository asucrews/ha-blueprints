# HAIR Ceiling Fan Remote Sync (v1.0.0)

Automation blueprint (`domain: automation`) that keeps template ceiling fan and fan-light helper entities synchronized with physical handheld remote presses reported as HAIR `event` entities.

## Files

- [`hair_ceiling_fan_remote_sync.yaml`](hair_ceiling_fan_remote_sync.yaml) (`v1.0.0`, min HA `2024.10.0`)
- [`CHANGELOG_hair_ceiling_fan_remote_sync.md`](CHANGELOG_hair_ceiling_fan_remote_sync.md)

## How It Works

1. Triggers on state changes (`not_from: unavailable`, `not_to: [unavailable, unknown]`) for the 8 fan button `event` entities and optional `light_power_event` (disabled via `enabled:` when empty).
2. Condition rejects attribute-only updates, startup restores, manual UI runs, and any event whose `event_type` attribute is not `'single_press'`.
3. Dispatches by `trigger.id`:
   - `fan_power`: toggles `fan_state_helper` when `has_value(fan_state_helper)`.
   - `fan_speed_1`..`fan_speed_6`: turns on `fan_state_helper`, sets `fan_speed_percentage_helper` to `(speed * 100 / 6) | int`, and selects `speed | string` on `fan_speed_preset_helper`.
   - `fan_direction`: toggles `fan_direction_helper` between `'forward'` and `'reverse'` when its current state is valid.
   - `light_power`: toggles `light_brightness_helper` between `0` and `100` when configured, valid, and numeric.
4. Never sends RF commands.

## Standards Notes

- `mode: queued` (`max: 20`, `max_exceeded: silent`): preserves the order of rapid handheld remote presses without dropping or racing helper updates.
- Controls & Gating (`automation_override`, `blocking_entities`, `extra_conditions`, `respect_others`) are omitted because this automation only keeps helper state in sync with physical handheld remote presses and never sends RF or commands physical devices.
