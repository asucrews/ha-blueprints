# Z-Wave Scene Switch Examples

Blueprint source:
- `blueprints/automation/zwave_scene_switch/v1/zwave_scene_switch.yaml`

Files:
- `living_room_automation.yaml` — generic automation instance showing placeholder device IDs and actions for single press, double tap, and Inovelli config button press.

How to use:
1. Copy `living_room_automation.yaml` into your Home Assistant automations configuration (or create an automation from `Z-Wave Scene Switch (1.1.1)` in the UI).
2. Update `use_blueprint.path` (replace the whole path with the installed one, e.g. `asucrews/<filename>.yaml` after a standard GitHub import), replace `YOUR_ZOOZ_OR_INOVELLI_DEVICE_ID` with your Z-Wave JS switch device ID(s), and replace the placeholder entity IDs with your own lights, fans, or scripts.
