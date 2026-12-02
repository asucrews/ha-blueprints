# CHANGELOG — Light Flash Alert

## v1.0.0

Initial release.

- Binary-sensor (`off` → `on`) flash alert automation (`mode: single`, `max_exceeded: silent`) supporting multiple trigger sensors and multiple lights.
- Filters out `unavailable`/`unknown` lights and snapshots `candidates` as lights whose state is `off` at alert start; stops cleanly if none are off, leaving already-on motion or manual lights untouched.
- Recomputes `flash_set` (`candidates` currently `off`) before each `light.turn_on` (`rgb_color`, `flash_brightness_pct`, `transition: 0`) and `clear_set` (`candidates` currently `on` with `color_mode != 'color_temp'`) before each `light.turn_off` (`transition: 0`), with `continue_on_error: true` on all light calls so per-light errors are tolerated and cleanup always runs; skips the gap delay after the last flash (`not repeat.last`), then waits `1 s` and runs a final post-loop `clear_set` check so late-reporting lights are caught and any motion cycle starting during a gap drops out automatically once Home Assistant shows the light `on` in `color_temp`.
- Optional `alarm_control_panel` colour selection: uses `armed_color` (default `[255, 0, 0]`) when state starts with `armed_` or is `triggered`, `arming`, or `pending`; otherwise (including `disarmed`, `unavailable`, `unknown`, or no panel configured) uses `disarmed_color` (default `[0, 255, 0]`).
- Configurable `flash_count` (default `3`), `flash_on_time` (default `0.5 s`), `flash_gap` (default `0.5 s`), and `flash_brightness_pct` (default `100%`).
