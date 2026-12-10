# Lights Based on Sun Examples

Blueprint source:
- `blueprints/automation/lights_at_sunset/v1/lights_at_sunset.yaml`

No companion package template or helper entities are required beyond a sun phase `sensor` entity reporting `"night"`.

Files:
- `exterior_lights_automation.yaml` — generic automation instance controlling primary, secondary, and optional accent lights with a sun phase sensor, sunset/sunrise offsets, optional fixed turn-on time, and brightness/kelvin settings.

How to use:
1. Copy `exterior_lights_automation.yaml` into your Home Assistant automations configuration (or create an automation from `Lights Based on Sun (Offset Restore) (1.2.0)` in the UI).
2. Update `use_blueprint.path` (replace the whole path with the installed one, e.g. `asucrews/<filename>.yaml` after a standard GitHub import) and replace the placeholder entity IDs with your own lights and sun phase sensor.
3. Adjust `sunset_offset`, `sunrise_offset`, `fixed_on_time` (for example `"20:00:00"` or `""` to disable), **Light settings (optional)** (`brightness_pct`, `color_temp_kelvin`), and **Controls & Gating (optional)** (`automation_override`, `blocking_entities`, `extra_conditions`) as needed.
