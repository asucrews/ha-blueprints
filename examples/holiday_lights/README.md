# Holiday Lights Examples

Blueprint source:
- `blueprints/automation/holiday_lights/v1/holiday_lights.yaml`

No companion package template or helper entities are required.

Files:
- `exterior_lights_automation.yaml` — generic automation instance applying monthly RGB colours from `12:00:00` to `00:00:00`, white light outside that window, and optional LIFX moving themes on an accent string light.

How to use:
1. Copy `exterior_lights_automation.yaml` into your Home Assistant automations configuration (or create an automation from `Holiday Lights (1.0.0)` in the UI).
2. Update `use_blueprint.path` (replace the whole path with the installed one, e.g. `asucrews/<filename>.yaml` after a standard GitHub import) and replace the placeholder entity IDs with your own lights (and remove or clear the `lifx` inputs if you do not use LIFX).
3. Adjust `month_colors`, `colour_start_time`, `white_time`, `brightness_pct`, `white_kelvin`, `month_themes`, and **Controls & Gating (optional)** (`automation_override`, `blocking_entities`, `extra_conditions`) as needed.
