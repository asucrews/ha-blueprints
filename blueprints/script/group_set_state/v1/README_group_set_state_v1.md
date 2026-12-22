# Set group state (v1.0.0)

Script blueprint (`domain: script`) that turns a group of `light`, `fan`, `switch`, and/or `input_boolean` entities on or off, with optional opposite-state filtering for toggle-controlled devices.

## Files

- [`group_set_state.yaml`](group_set_state.yaml) (`v1.0.0`, min HA `2026.12.1`)
- [`CHANGELOG_group_set_state.md`](CHANGELOG_group_set_state.md)

## How It Works

1. Normalizes `entities` into a list of non-empty entity IDs.
2. When `only_opposite` is `false` (default), keeps the full `entities` list as `targets`.
3. When `only_opposite` is `true`, filters `entities` using `is_state(opposite_state)` (`'off'` when `target_state == 'on'`, `'on'` when `target_state == 'off'`), skipping entities already at the target state as well as `unavailable`/`unknown` entities.
4. If `targets` is non-empty and `target_state` is `'on'` or `'off'`, calls `homeassistant.turn_on` or `homeassistant.turn_off` targeting `targets`.

## Standards Notes

- `mode: single` (`max_exceeded: silent`): group set-state commands must not overlap, and duplicate triggers while running can be dropped safely.
- Controls & Gating (`automation_override`, `blocking_entities`, `extra_conditions`, `respect_others`) are omitted because this is an explicit user/caller-invoked action script rather than an autonomous automation.
