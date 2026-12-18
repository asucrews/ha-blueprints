# Door Open Light v1

Turns lights on when a door opens, but only when it is dark and every selected light is off. Create one automation per door or room.

## Files

- `door_open_light.yaml` — automation blueprint (`v1.0.0`).
- `CHANGELOG_door_open_light.md` — version history.

## What the Blueprint Does

- **Trigger** (state, `from: off`, `to: on`): any selected door sensor opens. `unavailable` / `unknown` → `on` (after a restart or a dropped sensor) never fires.
- **Conditions** (all must pass):
  - the night entity is `on` (empty input = any time; `unavailable` / `unknown` = not night);
  - the automation override is not `on`;
  - no blocking entity is `on`;
  - the optional extra conditions pass.
- **Action:** only if **every** selected light is `off`, call `light.turn_on` on the selected lights. A light that is `on`, `unavailable` or `unknown` skips the run.
- **Brightness:** none is sent unless `brightness_pct` is above 0, so each light comes on at its own turn-on level (for example a bulb on-level you set elsewhere). Lights that only support on/off ignore a brightness anyway.
- **Mode:** `single`, `max_exceeded: silent`.
- **Manual Run:** skips the conditions (night, override, blockers, extra conditions) and turns the lights on if they are all off. Use it to test the lights and read the trace.
- **No auto-off:** nothing turns the lights off again. Turn them off by hand or with another automation.

## Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `door_sensors` | `entity` (`binary_sensor`, multiple) | required | Door or contact sensors; any `off` → `on` triggers |
| `lights` | `entity` (`light`, multiple) | required | Lights to turn on; all must be `off` |
| `brightness_pct` | `number` (0-100) | `0` | Brightness sent with the turn-on; 0 sends none |
| `night_entity` | `entity` (`binary_sensor` / `input_boolean`) | empty | Must be `on`; empty = any time |
| `extra_conditions` | `condition` | `[]` | Extra conditions (for example a time range) |
| `automation_override` | `entity` (`input_boolean`) | empty | `on` = do nothing |
| `blocking_entities` | `entity` (`input_boolean` / `binary_sensor`, multiple) | `[]` | Any `on` = do nothing |

## Notes & Limits

- **A door opened in the dark early morning** turns the lights on, and they stay on: there is no auto-off. Limit it with the night entity or an `extra_conditions` time range.
- **Missed opens:** a door opened while Home Assistant restarts, automations reload or the sensor is `unavailable` is missed.
- **Group lights** count as one light: a group is `off` only when every member is off.
