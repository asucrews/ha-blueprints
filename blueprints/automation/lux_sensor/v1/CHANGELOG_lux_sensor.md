# CHANGELOG — LUX Sensor Stable

## v1.1.0

Promoted from legacy and parameterized the night-mode entity.

- Promoted `lux_sensor.yaml` from legacy into `blueprints/automation/lux_sensor/v1/` with updated `source_url`, `author: asucrews`, and `Version: 1.1.0` description line.
- Added `night_entity` input (`entity` selector, default `binary_sensor.night`) replacing the hard-coded `binary_sensor.night` state condition.
- Preserved all trigger, delay, cover-state, threshold comparison, `input_number.set_value` (`0` / `100`), and `mode: single` behavior.
