# Group toggle (v1.0.0)

Script blueprint (`domain: script`) that toggles a group of `light` entities together: if any light is `on`, turns them all off; otherwise turns them all on with optional `brightness_pct` and `color_temp_kelvin`.

## Files

- [`group_toggle.yaml`](group_toggle.yaml) (`v1.0.0`, min HA `2026.12.1`)
- [`CHANGELOG_group_toggle.md`](CHANGELOG_group_toggle.md)

## How It Works

1. Normalizes `lights` into a list of non-empty `light` entity IDs and exits cleanly if empty.
2. Evaluates `lights | select('is_state', 'on') | list | count > 0`:
   - True (at least one light is `on`) → calls `light.turn_off` targeting all `lights`.
   - False (no light is `on`) → builds `data` with only non-zero `brightness_pct` / `color_temp_kelvin` and calls `light.turn_on` targeting all `lights`.

## Standards Notes

- `mode: single` (`max_exceeded: silent`): prevents overlapping toggle calls from interleaving turn-on and turn-off commands.
- Controls & Gating (`automation_override`, `blocking_entities`, `extra_conditions`, `respect_others`) are omitted because this is an explicit user-triggered toggle script rather than an autonomous automation.
