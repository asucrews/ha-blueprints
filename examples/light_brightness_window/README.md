# Light Brightness Window Examples

Blueprint source:
- `blueprints/automation/light_brightness_window/v1/light_brightness_window.yaml`

Files:
- `witb_room_automation.yaml` — room paired with WITB+ Actions (`use_night_profile: true`), reading the room's shared `room_slug_actions_*` night/day helpers, `binary_sensor.room_slug_occupied_effective`, and `input_boolean.room_slug_automation_override`.
- `standalone_automation.yaml` — standalone room or light group using static times and brightness percentages (no helpers) with one device `on_level_entities` example.

How to use:
1. Copy the matching example into your Home Assistant automations configuration (or create an automation from `Light Brightness Window (1.1.0)` in the UI).
2. Update `use_blueprint.path` (replace the whole path with the installed one, e.g. `asucrews/<filename>.yaml` after a standard GitHub import) and replace the `light.example_*`, `number.example_*`, and `room_slug` placeholders with your own entity IDs.
3. For WITB+ paired rooms, confirm `use_night_profile` is enabled in the room's WITB+ Actions automation.
