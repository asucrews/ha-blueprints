# LUX Sensor Stable Examples

Blueprint source:
- `blueprints/automation/lux_sensor/v1/lux_sensor.yaml`

Companion package template:
- `blueprints/automation/lux_sensor/v1/lux_sensor_package_template.yaml`

Files:
- `living_room_automation.yaml` — generic automation instance binding a room lux sensor, target `input_number` helper, `night_entity`, optional cover entities, and day/night thresholds.

Prerequisite helper (copy [`blueprints/automation/lux_sensor/v1/lux_sensor_package_template.yaml`](../../blueprints/automation/lux_sensor/v1/lux_sensor_package_template.yaml) or create a Number helper in the Home Assistant UI):

```yaml
input_number:
  living_room_light_level:
    name: Living Room Light Level
    min: 0
    max: 100
    step: 1
```

How to use:
1. Create the target `input_number` helper from `blueprints/automation/lux_sensor/v1/lux_sensor_package_template.yaml` (replacing `room_slug` / `Room Friendly Name`) or in the Home Assistant UI.
2. Copy `living_room_automation.yaml` into your Home Assistant automations configuration (or create an automation from `LUX Sensor Stable (1.2.1)` in the UI).
3. Update `use_blueprint.path` (replace the whole path with the installed one, e.g. `asucrews/<filename>.yaml` after a standard GitHub import) and replace the placeholder entity IDs and lux thresholds with your own. Optionally configure `hold_seconds` under **Timing (optional)** and `automation_override`, `blocking_entities`, or `extra_conditions` under **Controls & Gating (optional)**.
