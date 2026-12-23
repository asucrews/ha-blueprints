# Door Open Light

Implementation documentation for `door_open_light.yaml` (`v1.1.0`).

## Source

- Blueprint: `blueprints/automation/door_open_light/v1/door_open_light.yaml`
- Blueprint README: `blueprints/automation/door_open_light/v1/README_door_open_light_v1.md`
- Changelog: `blueprints/automation/door_open_light/v1/CHANGELOG_door_open_light.md`
- Runtime test: `tests/door_open_light_runtime.py`
- Example: `examples/door_open_light/example_door_open_light_automation.yaml`

## Scope

Turns lights on when a door opens, when it is dark and every selected light is off. One automation instance per door or room. Optionally turns the lights back off a fixed time after the doors close.

- **Does:** trigger on `off` → `on` of the selected door sensors, check an optional night entity, override, blocking entities and extra conditions, and call `light.turn_on` on the selected lights with no brightness unless one is set. With `auto_off_minutes` above 0 it then snapshots the lights it turned on and calls `light.turn_off` on the ones still unchanged once the doors have been closed for the set minutes.
- **Does not:** track who turned a light on, delay (other than the 10 s wait after the turn-on that auto-off uses), retry, or act on a light that is already on. With `auto_off_minutes` at 0 it never turns lights off. Night entity and extra conditions are not rechecked at the auto-off.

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
| `auto_off_minutes` | `number` (0-240) | `0` | Minutes after the doors close before the run's lights go off; 0 = never |

## Behavior

- **Mode:** `single`, `max_exceeded: silent`. A run is one service call plus the optional auto-off wait; a second door open meanwhile starts no new run, but the wait watches the doors, so the countdown restarts.
- **Trigger:** state, `from: "off"`, `to: "on"`, so `unavailable` / `unknown` → `on` and attribute-only changes never fire.
- **Conditions:** night entity (template, optional), override not `on` (template, optional), no blocker `on` (template), `and` of `extra_conditions`.
- **Actions:** `if` every selected light is `off` (a `state` condition on the list) then `light.turn_on` on the lights. `data` carries `brightness_pct` only when it is above 0; otherwise no data is sent. The all-off guard is in the actions so a manual Run, which skips the conditions, still never turns on a light that is already on.
- **Auto-off (optional):** with `auto_off_minutes` above 0 the run stays alive after the turn-on: a fixed 10 s ramp delay, a snapshot (entity, `last_changed` timestamp, brightness or null) of every selected light that is `on`, then a `repeat` / `wait_for_trigger` loop (any selected light or door state change wakes it; timeout is the remaining countdown while the doors are closed, minimum 1 s, or a 30 min slow recheck while a door holds the lights) that recomputes from live states each pass. When the countdown is due and a light is still ours (still `on`, same `last_changed`, brightness within 3 of the snapshot with null equal to null), and the override and blocking entities are clear, `light.turn_off` runs on the lights still ours. With 0 the run ends right after the turn-on.
- **Restarts:** no timers or waits are recovered. A door opened during a restart or reload is missed, and a restart, reload or disable during the auto-off wait leaves the lights on.

## Setup Order

1. Install `blueprints/automation/door_open_light/v1/door_open_light.yaml`.
2. Create an automation from `Door Open Light (1.1.0)` per door or room.
3. Optionally set `auto_off_minutes` (for example 10) so the run's lights go off after the doors close.
4. Test with the automation's Run action (it skips the conditions) and read the trace.
