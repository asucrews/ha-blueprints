# Door Open Light v1

Turns lights on when a door opens, but only when it is dark and every selected light is off. Create one automation per door or room. Optionally turns the lights back off a fixed time after the doors close.

## Files

- `door_open_light.yaml` — automation blueprint (`v1.1.0`).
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
- **Auto-off** (optional, `auto_off_minutes` above 0): after the turn-on the run waits 10 s for ramps, then snapshots each selected light that is `on` (entity, `last_changed`, brightness). Only those lights are "ours". The run then waits until every door sensor is `off` and the set minutes have passed since the latest of the turn-on and each door's `last_changed`, and calls `light.turn_off` on the lights that are still ours. A door that is open, `unavailable` or `unknown` holds the lights on. A light that was switched off, switched off and on again, became `unavailable` or was dimmed by hand is left alone; the rest still go off. At the off, the override and blocking entities are checked again (night entity and extra conditions are not rechecked). With 0 (the default) the run ends right after the turn-on, exactly as in 1.0.0.
- **Mode:** `single`, `max_exceeded: silent`. A second door open during the wait starts no new run, but the wait watches the doors, so the countdown restarts.
- **Manual Run:** skips the conditions (night, override, blockers, extra conditions) and turns the lights on if they are all off. Use it to test the lights and read the trace. With auto-off on and the doors already closed it still waits the full set minutes.
- **No auto-off at 0:** nothing turns the lights off again. Turn them off by hand or with another automation.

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
| `auto_off_minutes` | `number` (0-240) | `0` | Minutes after the doors close before the run's lights go off; 0 = never |

## Notes & Limits

- **A door opened in the dark early morning** turns the lights on, and with auto-off at 0 they stay on: limit it with the night entity or an `extra_conditions` time range.
- **An HA restart, a reload that changes this automation, a reload of a selected light's or door's integration, group or template, or disabling the automation** ends or skips the auto-off wait, and the lights stay on (1.0.0 behaviour).
- **Colour-only changes** during the wait aren't seen, so the light still goes off; another automation changing brightness counts as a change and leaves that light on.
- **A light that is already on** at the turn-on is never taken over.
- **Missed opens:** a door opened while Home Assistant restarts, automations reload or the sensor is `unavailable` is missed.
- **Group lights** count as one light: a group is `off` only when every member is off. If one member is switched off but the group stays `on` at about the same average brightness, the rest still go off when due.
- **A light still not reporting `on` 10 s after the turn-on** is not tracked and stays on; only lights reporting `on` at the snapshot are ours.
- **A light dimmed and then restored to about its original level** counts as unchanged and still goes off when due.
