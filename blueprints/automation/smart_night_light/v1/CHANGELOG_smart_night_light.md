# CHANGELOG — Smart Night Light

## v1.0.0

Initial release.

- Motion-triggered night light automation (`mode: single`, `max_exceeded: silent`) with no helper entities required.
- Pre-turn-on gating: light must be `off`, support colour temperature with `color_temp_kelvin` within its supported Kelvin range (otherwise the automation does nothing), illuminance `<= lux_threshold` (with `unknown`/`unavailable` treated as dark), optional `enable_entity` `on`, and optional `extra_conditions`.
- Turns on with configurable `brightness_pct` (default `30%`), `color_temp_kelvin` (default `2200 K`), and `1 s` transition.
- Extends while motion continues via a level-based loop that waits for `motion_sensor` to be `off`, counts `on_time` (default `2 min`) from `motion_sensor`'s `last_changed` — even if motion already cleared during switch-on — and re-arms whenever motion leaves `off` (`not_to: "off"`), while holding the light until `safety_timeout` (default `30 min` from switch-on, minimum effective `10 s`) if motion becomes `unknown` or `unavailable`.
- Ends the cycle immediately whenever the light turns `off`, and preserves manual overrides based on observable light state: if `light_entity` is no longer `on` in `color_temp` mode within `±3` of target brightness and `±60 K` of target colour temperature, the automation leaves it alone.
- Post-off `cooldown` delay (default `5 s`) to avoid immediate re-triggers when turning off.
