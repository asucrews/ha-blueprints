# Smart Dimmer Examples

Blueprint source:
- `blueprints/automation/smart_dimmer/v1/smart_dimmer.yaml`

Files:
- `living_room_automation.yaml` — generic automation instance mapping single press, double tap, and config button presses on an Inovelli `VZW31-SN` switch.

How to use:
1. Copy `living_room_automation.yaml` into your Home Assistant automations configuration (or create an automation from `Inovelli Smart Dimmer FKA 2-1 Switch - VZW31-SN - ZWave-JS (1.1.0)` in the UI).
2. Update `use_blueprint.path` (replace the whole path with the installed one, e.g. `asucrews/<filename>.yaml` after a standard GitHub import), replace `YOUR_VZW31SN_DEVICE_ID` with your switch's Z-Wave JS device ID, and replace the placeholder entity IDs with your own lights or scenes.
