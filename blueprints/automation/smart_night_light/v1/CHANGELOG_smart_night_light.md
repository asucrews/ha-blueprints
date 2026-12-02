# CHANGELOG — Smart Night Light

## v1.0.0

Initial release.

- Motion-triggered night light automation (`mode: single`, `max_exceeded: silent`) with no helper entities required.
- Pre-turn-on gating: light must be `off`, illuminance `<= lux_threshold` (with `unknown`/`unavailable` treated as dark), optional `enable_entity` `on`, and optional `extra_conditions`.
- Turns on with configurable `brightness_pct` (default `30%`), `color_temp_kelvin` (default `2200 K`), and `1 s` transition.
- Extends while motion continues via `wait_for_trigger` (`motion_sensor` `off` for `on_time`, default `2 min`), capped by `safety_timeout` (default `30 min`).
- Preserves manual overrides by detecting foreign contexts (`context.id != run_context_id` with `user_id` or `parent_id` set) and external `off` transitions during the wait and checking the same foreign-context rule before turning off, while ignoring device-originated attribute reports.
- Post-off `cooldown` delay (default `5 s`) to avoid immediate re-triggers when turning off.
