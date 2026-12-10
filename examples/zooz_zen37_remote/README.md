# Zooz ZEN37 Wall Remote Examples

Blueprint source:
- `blueprints/automation/zooz_zen37_remote/v1/zooz_zen37_remote.yaml`

No companion package template or helper entities are required.

Files:
- `living_room_automation.yaml` — generic automation instance showing a placeholder device ID, light toggle action, and script-hook toggle pattern with `script.turn_on`.

How to use:
1. Copy `living_room_automation.yaml` into your Home Assistant automations configuration (or create an automation from `Zooz ZEN37 Wall Remote (1.0.1)` in the UI).
2. Update `use_blueprint.path` (replace the whole path with the installed one, e.g. `asucrews/<filename>.yaml` after a standard GitHub import), replace `YOUR_ZOOZ_ZEN37_DEVICE_ID` with your Z-Wave JS ZEN37 device ID, and replace the placeholder entity IDs with your own lights or scripts.
