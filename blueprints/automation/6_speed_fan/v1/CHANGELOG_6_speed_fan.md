# CHANGELOG — 6 Speed Ceiling Fan Remote

## v1.1.0

Promoted from legacy and removed instance-specific RF code defaults.

- Promoted `6_speed_fan.yaml` from legacy into `blueprints/automation/6_speed_fan/v1/` with updated `source_url`, `author: asucrews`, and `Version: 1.1.0` description line.
- Removed default RF codes from all 9 code inputs (`code_light`, `code_fan`, `code_preset_1`–`code_preset_6`, `code_direction`); each instance must now supply its own remote codes.
- Kept the generic `protocol` default (`4`) and `rf_event` default (`esphome.rf_code_received`).
- Preserved trigger, variable extraction, and `choose` action logic (`mode: single`, `max_exceeded: silent`).
