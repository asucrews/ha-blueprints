# Light Inferred From Lux Delta

Implementation documentation for `lux_sensor_sync.yaml` (`v1.1.1`).

## Scope

Infers whether an uncontrolled light (such as a fan-mounted light, relay-only circuit, or switched outlet on a dumb switch) is on or off from a lux delta sensor (`delta = max(lux - adaptive_baseline, 0)`), and writes the inferred state to an `input_boolean`. WITB+ Actions `light_gating_entity` accepts only a `binary_sensor`, so expose the boolean through a template binary sensor before using it as a gate.

- **Does:** Infer ON when `delta_sensor` stays strictly above `on_threshold` for `on_for_seconds`, infer OFF when it stays strictly below `off_threshold` for `off_for_seconds`, optionally suppress infer-ON right after sensor restore from `unknown`/`unavailable`, and reconcile state 30 seconds after Home Assistant startup.
- **Does not:** Directly control lights, or validate at load time that `on_threshold > off_threshold`.

## Source

- Blueprint: `blueprints/automation/lux_sensor_sync/v1/lux_sensor_sync.yaml`
- Blueprint README: `blueprints/automation/lux_sensor_sync/v1/README_lux_sensor_sync_v1.md`
- Companion package template: `blueprints/automation/lux_sensor_sync/v1/lux_sensor_sync_package_template.yaml`
- Changelog: `blueprints/automation/lux_sensor_sync/v1/CHANGELOG_lux_sensor_sync.md`
- Rules: `blueprints/automation/lux_sensor_sync/v1/rules_lux_sensor_sync.md`
- Use cases: `blueprints/automation/lux_sensor_sync/v1/use_cases_lux_sensor_sync.md`

## Min HA Version

`2026.12.1`

## Inputs

| Section | Input | Type | Default | Purpose |
|---|---|---|---|---|
| `required_entities` | `delta_sensor` | `entity` (`sensor`) | required | Lux above ambient baseline (`sensor.<room_slug>_lux_delta`) |
| `required_entities` | `light_boolean` | `entity` (`input_boolean`) | required | Output boolean tracking inferred light state |
| `optional_settings` | `on_threshold` | `number` (`1–500`, lx) | `40` | Delta above which light is inferred ON |
| `optional_settings` | `on_for_seconds` | `number` (`0–120`, s) | `10` | Debounce duration above `on_threshold` |
| `optional_settings` | `off_threshold` | `number` (`0–500`, lx) | `15` | Delta below which light is inferred OFF |
| `optional_settings` | `off_for_seconds` | `number` (`0–300`, s) | `15` | Debounce duration below `off_threshold` |
| `optional_settings` | `suppress_infer_on_after_sensor_restore` | `boolean` | `true` | Suppress infer-ON when `delta_sensor` just restored from `unknown`/`unavailable` |

## Behavior

- **Mode:** `restart`.
- **Triggers:** `numeric_state` `above: on_threshold` for `on_for_seconds` (`light_on`), `numeric_state` `below: off_threshold` for `off_for_seconds` (`light_off`), and `homeassistant` `start` (`ha_start`).
- **Actions (`choose`):**
  - `light_on`: turns on `light_boolean` unless `suppress_infer_on_after_sensor_restore` is `true` and `from_state` was `unknown`/`unavailable`.
  - `light_off`: turns off `light_boolean` (never suppressed).
  - `ha_start`: delays 30 s, then sets `light_boolean` ON if delta > `on_threshold` or OFF if delta < `off_threshold`.

## Setup Order

1. Create or supply the inferred-light `input_boolean` for the room (`input_boolean.<room_slug>_fan_light_inferred`; `lux_sensor_sync_package_template.yaml` references this entity via normal `room_slug` substitution and does not create it).
2. Generate and load the companion sensors package from `lux_sensor_sync_package_template.yaml` (`python3 blueprints/generate_witb_packages_templated.py --config lux_rooms.yaml --key-suffix _lux --template <template path> --out packages/lux`), with the room's `__LUX_SENSOR__` set under `tokens:` in the config (the physical lux sensor `entity_id`; pass `--tuning-helpers` only if you want the opt-in tuning `input_boolean`/`input_number` entities).
3. Install `blueprints/automation/lux_sensor_sync/v1/lux_sensor_sync.yaml`.
4. Create an automation from `Light Inferred From Lux Delta (1.1.1)` and bind `delta_sensor` (`sensor.<room_slug>_lux_delta`) and `light_boolean` (the same `input_boolean.<room_slug>_fan_light_inferred` entity).
5. Tune `on_threshold` (> `off_threshold` by 10–20 lx) and debounce timings for your room's lighting.
