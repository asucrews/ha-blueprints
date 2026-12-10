# Smart Night Light Examples

Blueprint source:
- `blueprints/automation/smart_night_light/v1/smart_night_light.yaml`

Files:
- `hallway_automation.yaml` — generic automation instance for a hallway night light with built-in motion and illuminance sensors (e.g. Third Reality 3RSNL02043Z).

How to use:
1. Disable the device's built-in local routine on the night light (per the manual, any hub command pauses it for 12 h).
2. Copy `hallway_automation.yaml` into your Home Assistant automations configuration (or create an automation from `Smart Night Light (1.5.2)` in the UI).
3. Update `use_blueprint.path` (replace the whole path with the installed one, e.g. `asucrews/<filename>.yaml` after a standard GitHub import) and replace the placeholder entity IDs with your own light, motion sensor, illuminance sensor, and optional helper.
