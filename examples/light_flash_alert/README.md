# Light Flash Alert Examples

Blueprint source:
- `blueprints/automation/light_flash_alert/v1/light_flash_alert.yaml`

Files:
- `entry_doors_automation.yaml` — generic automation instance flashing two colour-capable night lights on exterior door openings, choosing green when disarmed and red when armed.

How to use:
1. Ensure the target lights support RGB/XY colour (`rgb_color`).
2. Copy `entry_doors_automation.yaml` into your Home Assistant automations configuration (or create an automation from `Light Flash Alert (1.1.0)` in the UI).
3. Update `use_blueprint.path` (replace the whole path with the installed one, e.g. `asucrews/<filename>.yaml` after a standard GitHub import) and replace the placeholder entity IDs with your own binary sensors, lights, and optional alarm control panel.
4. Works alongside `smart_night_light` `1.0.0` with no special pairing settings needed (already-on lights are not flashed, and motion cycles starting during a gap drop out automatically).
