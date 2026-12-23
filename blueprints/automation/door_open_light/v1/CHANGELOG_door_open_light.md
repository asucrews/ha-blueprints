# CHANGELOG — Door Open Light

## v1.1.0

- New optional `auto_off_minutes` (0 = never, 0-240, default 0): after the turn-on the run waits 10 s for ramps, snapshots each selected light that is `on` (entity, `last_changed`, brightness), then waits until all door sensors are `off` and the set minutes have passed since the latest of the turn-on and each door's `last_changed`, and calls `light.turn_off` on the lights that are still unchanged. A door that stays open (or is `unavailable` / `unknown`) holds the lights on; a light switched off, off-and-on, `unavailable` or dimmed by hand is left alone while the rest still go off. The override and blocking entities are rechecked at the off; night entity and extra conditions are not.
- With `auto_off_minutes` at 0 the run ends right after the turn-on, exactly as in 1.0.0.
- `mode: single` stays: a second door open during the wait starts no new run, but the wait watches the doors, so the countdown restarts.

## v1.0.0

Initial release.

- Turns the selected lights on when a selected door sensor goes `off` → `on`. The state trigger sets `from` and `to`, so `unavailable` / `unknown` → `on` never fires.
- Acts only if every selected light is `off`; a light that is `on`, `unavailable` or `unknown` skips the run.
- Optional `night_entity` (binary sensor or input_boolean) must be `on`; empty means any time, and `unavailable` / `unknown` count as not night.
- `light.turn_on` is sent with no data unless `brightness_pct` is above 0, so each light uses its own turn-on level.
- Optional `automation_override`, `blocking_entities` (any `on` = do nothing) and `extra_conditions`.
- `mode: single`, `max_exceeded: silent`. A manual Run skips the conditions and turns the lights on if they are all off.
- No auto-off.
