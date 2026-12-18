# Door Open Light

Implementation documentation for `door_open_light.yaml` (`v1.0.0`).

## Source

- Blueprint: `blueprints/automation/door_open_light/v1/door_open_light.yaml`
- Blueprint README: `blueprints/automation/door_open_light/v1/README_door_open_light_v1.md`
- Changelog: `blueprints/automation/door_open_light/v1/CHANGELOG_door_open_light.md`
- Runtime test: `tests/door_open_light_runtime.py`
- Example: `examples/door_open_light/example_door_open_light_automation.yaml`

## Scope

Turns lights on when a door opens, when it is dark and every selected light is off. One automation instance per door or room.

- **Does:** trigger on `off` → `on` of the selected door sensors, check an optional night entity, override, blocking entities and extra conditions, and call `light.turn_on` on the selected lights with no brightness unless one is set.
- **Does not:** turn lights off, track who turned a light on, delay, retry, or act on a light that is already on.

## Min HA Version

`2026.12.1`.

## Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `door_sensors` | `entity` (`binary_sensor`, multiple) | required | Door or contact sensors; any `off` → `on` triggers |
| `lights` | `entity` (`light`, multiple) | required | Lights to turn on; all must be `off` |
| `brightness_pct` | `number` (0-100) | `0` | Brightness sent with the turn-on; 0 sends none |
| `night_entity` | `entity` (`binary_sensor` / `input_boolean`) | empty | Must be `on`; empty = any time; `unavailable` / `unknown` = not night |
| `extra_conditions` | `condition` | `[]` | Extra conditions (for example a time range) |
| `automation_override` | `entity` (`input_boolean`) | empty | `on` = do nothing |
| `blocking_entities` | `entity` (`input_boolean` / `binary_sensor`, multiple) | `[]` | Any `on` = do nothing |

## Behavior

- **Mode:** `single`, `max_exceeded: silent`. A run is one service call; a second door open meanwhile is ignored.
- **Trigger:** state, `from: "off"`, `to: "on"`, so `unavailable` / `unknown` → `on` and attribute-only changes never fire.
- **Conditions:** night entity (template, optional), override not `on` (template, optional), no blocker `on` (template), `and` of `extra_conditions`.
- **Actions:** `if` every selected light is `off` (a `state` condition on the list) then `light.turn_on` on the lights. `data` carries `brightness_pct` only when it is above 0; otherwise no data is sent. The all-off guard is in the actions so a manual Run, which skips the conditions, still never turns on a light that is already on.
- **Restarts:** no timers or waits, so no recovery is needed. A door opened during a restart or reload is missed.

## Setup Order

1. Install `blueprints/automation/door_open_light/v1/door_open_light.yaml`.
2. Create an automation from `Door Open Light (1.0.0)` per door or room.
3. Test with the automation's Run action (it skips the conditions) and read the trace.
