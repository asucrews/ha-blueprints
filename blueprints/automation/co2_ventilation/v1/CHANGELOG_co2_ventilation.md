# CHANGELOG — CO2 Ventilation

## v1.0.0

Initial release.

- CO2-triggered exhaust fan automation (`co2_enabled`, `co2_on_threshold` 1000 ppm for `co2_on_for` 10 min, `co2_off_threshold` 800 ppm for `co2_off_for` 5 min, `min_run` 10 min, `max_run` 30 min) gated to a configurable daily sleep window (`window_start` 22:00 to `window_end` 07:00; crosses midnight when `start > end`; `start == end` means all day) with post-run `cooldown` (30 min).
- Optional daily scheduled ventilation flush (`schedule_enabled`, `schedule_time` 03:00, `schedule_duration` 30 min) that ignores the sleep window and cooldown, and extends any active CO2 run to at least `now + schedule_duration` while adding any newly turned-on fans that fit within `run_state`.
- Strict per-fan ownership tracking persisted as compact JSON in `run_state` (`input_text`, max 255): only fans that were `off` and available at start are recorded and turned off on stop; already-on fans are never recorded or turned off; externally turned-off fans are dropped immediately via `fan_change` without fighting (non-off transitions keep ownership); own writes are ignored via context matching (`mode: queued`, `max: 10`, `max_exceeded: silent`). Projected JSON length is checked against `min(255, helper max)` before any `turn_on` (over-limit starts turn nothing on and log a warning), and failed `input_text.set_value` writes roll back only the fans started in that run.
- Survives Home Assistant restarts and `automation_reloaded` (`ha_start`): stops expired active runs (`now >= u` or missing/`<= 0` `u`), preserves live runs for `run_end`, and reconciles idle state against the sleep window and CO2 threshold.
- Mixed-domain fan calls (`homeassistant.turn_on` / `turn_off` for `switch`, `fan`, and `light`) with `continue_on_error: true`, 5 s verify, and one re-send; persistent failures are omitted from ownership on start or logged via `system_log.write` on stop.
- Logbook entries (`logbook.log`) on start, extend, and stop naming the reason, CO2 reading, and fans.
- Controls: `automation_override`, `blocking_entities`, and `extra_conditions` block new starts/reconciles while allowing active runs to finish cleanly and external `fan_change` events to drop ownership.
