# CHANGELOG — Door Open Light

## v1.0.0

Initial release.

- Turns the selected lights on when a selected door sensor goes `off` → `on`. The state trigger sets `from` and `to`, so `unavailable` / `unknown` → `on` never fires.
- Acts only if every selected light is `off`; a light that is `on`, `unavailable` or `unknown` skips the run.
- Optional `night_entity` (binary sensor or input_boolean) must be `on`; empty means any time, and `unavailable` / `unknown` count as not night.
- `light.turn_on` is sent with no data unless `brightness_pct` is above 0, so each light uses its own turn-on level.
- Optional `automation_override`, `blocking_entities` (any `on` = do nothing) and `extra_conditions`.
- `mode: single`, `max_exceeded: silent`. A manual Run skips the conditions and turns the lights on if they are all off.
- No auto-off.
