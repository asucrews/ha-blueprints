# Air Purifier Group Reconciler

Implementation documentation for `air_purifier.yaml` (`v1.1.3`).

## Scope

Keeps a group of `fan` entities synchronized to two daily boost windows:
- **Does:** Set already-on purifiers to `boost_percentage` during `[first_start_time, first_end_time)` and `[second_start_time, second_end_time)`, restore `return_preset_mode` outside boost windows, skip no-op calls when already at target, and reconcile on boundaries, every 5 minutes, and at Home Assistant startup.
- **Does not:** Power on purifiers that were manually turned off during a boost window, or support midnight-spanning windows (`start > end`).

## Source

- Blueprint: `blueprints/automation/air_purifier/v1/air_purifier.yaml`
- Blueprint README: `blueprints/automation/air_purifier/v1/README_air_purifier_v1.md`
- Changelog: `blueprints/automation/air_purifier/v1/CHANGELOG_air_purifier.md`
- Rules: `blueprints/automation/air_purifier/v1/rules_air_purifier.md`
- Use cases: `blueprints/automation/air_purifier/v1/use_cases_air_purifier.md`

## Min HA Version

`2026.12.1`

## Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `purifier_entities` | `entity` (`fan`, multiple) | required | Air purifier entities managed as a group |
| `first_start_time` | `time` | `"09:00:00"` | Start of first daily boost window |
| `first_end_time` | `time` | `"09:40:00"` | End of first daily boost window |
| `second_start_time` | `time` | `"21:00:00"` | Start of second daily boost window |
| `second_end_time` | `time` | `"21:40:00"` | End of second daily boost window |
| `boost_percentage` | `number` (`1–100`, `%`) | `100` | Target fan speed percentage during boost windows |
| `return_preset_mode` | `text` | `auto` | Target preset mode outside boost windows |

## Behavior

- **Mode:** `queued` (`max: 2`), so boundary-time triggers are not silently dropped while an earlier reconcile run is in progress.
- **Triggers:** `time` at all four boost boundaries (`first_start_time`, `first_end_time`, `second_start_time`, `second_end_time`), `homeassistant` `start`, and `time_pattern` every 5 minutes (`/5`).
- **Actions:** Evaluates `should_boost` from `now().strftime('%H:%M:%S')`, then loops `for_each` over `purifier_entities`:
  - Inside a boost window: requires `states(entity) == 'on'` and `percentage | int(-1) != boost_pct`, then calls `fan.set_percentage`.
  - Outside a boost window: requires `preset_mode != return_mode`, then calls `fan.set_preset_mode`.

## Setup Order

1. Install `blueprints/automation/air_purifier/v1/air_purifier.yaml`.
2. Create an automation from `Air Purifier Group Reconciler (1.1.3)`.
3. Select the target `fan.*` entities (for example `fan.example_purifier`) and configure the two daily boost windows, `boost_percentage`, and `return_preset_mode`.
