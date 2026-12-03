# CHANGELOG — Lights Based on Sun (Offset Restore)

## v1.1.0

Promoted from legacy and generalized inputs for public reuse.

- Promoted `lights_at_sunset.yaml` from legacy into `blueprints/automation/lights_at_sunset/v1/` with updated `source_url`, `author: asucrews`, and `Version: 1.1.0` description line.
- Made input labels and descriptions generic (`Primary Lights`, `Secondary Lights`, `Accent Lights (Optional)`, `Sun Phase Sensor`).
- Removed the default entity from `sun_phase_sensor` so instances explicitly select their sun phase sensor.
- Added optional `fixed_on_time` (`time` selector, default `""` = disabled) and replaced the hard-coded fixed time trigger with a template trigger (`id: now`) that fires at the configured hour/minute when set and evaluates to `false` (no-op) when empty (minute precision; seconds ignored).
- Preserved sunset/sunrise offset triggers, manual-off restore triggers, brightness (`100%`), color temperature (`6500 K`), and `mode: single` behavior.
