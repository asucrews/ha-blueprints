# LUX Sensor Stable Examples

Blueprint source:
- `blueprints/automation/lux_sensor/v1/lux_sensor.yaml`

Files:
- `living_room_automation.yaml` — generic automation instance binding a room lux sensor, target `input_number` helper, `night_entity`, optional cover entities, and day/night thresholds.

Prerequisite helper (YAML example, or create a Number helper in the Home Assistant UI):

```yaml
input_number:
  living_room_light_level:
    name: Living Room Light Level
    min: 0
    max: 100
    step: 100
```

How to use:
1. Create the target `input_number` helper in Home Assistant.
2. Copy `living_room_automation.yaml` into your Home Assistant automations configuration (or create an automation from `LUX Sensor Stable (1.1.0)` in the UI).
3. Update `use_blueprint.path` and replace the placeholder entity IDs and lux thresholds with your own.
