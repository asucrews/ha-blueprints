# 6 Speed Ceiling Fan Remote Examples

Blueprint source:
- `blueprints/automation/6_speed_fan/v1/6_speed_fan.yaml`

Files:
- `living_room_automation.yaml` — generic automation instance using placeholder helper entities and placeholder RF codes.

Prerequisite helpers (YAML example, or create Helpers in the Home Assistant UI):

```yaml
input_boolean:
  living_room_ceiling_fan_light_state:
    name: Living Room Ceiling Fan Light State
  living_room_ceiling_fan_state:
    name: Living Room Ceiling Fan State

input_select:
  living_room_ceiling_fan_speed_preset:
    name: Living Room Ceiling Fan Speed Preset
    options:
      - "1"
      - "2"
      - "3"
      - "4"
      - "5"
      - "6"
  living_room_ceiling_fan_direction:
    name: Living Room Ceiling Fan Direction
    options:
      - forward
      - reverse
```

How to use:
1. Create the four helper entities above in Home Assistant.
2. Copy `living_room_automation.yaml` into your Home Assistant automations configuration (or create an automation from `6 Speed Ceiling Fan Remote (1.1.0)` in the UI).
3. Update `use_blueprint.path`, replace the placeholder helper entity IDs, and replace the placeholder RF codes (`"100000001"`–`"100000009"`) with the codes captured from your remote.
