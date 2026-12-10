# 6 Speed Ceiling Fan Remote Examples

Blueprint source:
- `blueprints/automation/6_speed_fan/v1/6_speed_fan.yaml`

Companion package template:
- `blueprints/automation/6_speed_fan/v1/6_speed_fan_package_template.yaml`

Files:
- `living_room_automation.yaml` — generic automation instance using placeholder helper entities, placeholder RF codes (including multiple comma-separated codes on `code_light`), and an optional echo filter.

Prerequisite helpers (copy [`blueprints/automation/6_speed_fan/v1/6_speed_fan_package_template.yaml`](../../blueprints/automation/6_speed_fan/v1/6_speed_fan_package_template.yaml) or create Helpers in the Home Assistant UI):

```yaml
input_boolean:
  living_room_ceiling_fan_state:
    name: Living Room Ceiling Fan State

input_number:
  living_room_ceiling_fan_light_brightness:
    name: Living Room Ceiling Fan Light Brightness
    min: 0
    max: 100
    step: 1
  living_room_ceiling_fan_speed_percentage:
    name: Living Room Ceiling Fan Speed Percentage
    min: 0
    max: 100
    step: 1

input_select:
  living_room_ceiling_fan_speed_preset:
    name: Living Room Ceiling Fan Speed Preset
    options:
      - "off"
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
1. Create the helper entities from `blueprints/automation/6_speed_fan/v1/6_speed_fan_package_template.yaml` (replacing `room_slug` / `Room Friendly Name`) or in the Home Assistant UI (`light_state` can be either an `input_boolean` or an `input_number`).
2. Copy `living_room_automation.yaml` into your Home Assistant automations configuration (or create an automation from `6 Speed Ceiling Fan Remote (1.2.0)` in the UI).
3. Update `use_blueprint.path` (replace the whole path with the installed one, e.g. `asucrews/<filename>.yaml` after a standard GitHub import), replace the placeholder helper entity IDs and `ignore_entity`, and replace the placeholder RF codes (`"100000001"`–`"100000010"`) with the codes captured from your remote.
