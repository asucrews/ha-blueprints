# Lights Based on Sun Examples

Blueprint source:
- `blueprints/automation/lights_at_sunset/v1/lights_at_sunset.yaml`

Files:
- `exterior_lights_automation.yaml` — generic automation instance controlling primary, secondary, and optional accent lights with a sun phase sensor and optional fixed turn-on time.

How to use:
1. Copy `exterior_lights_automation.yaml` into your Home Assistant automations configuration (or create an automation from `Lights Based on Sun (Offset Restore) (1.1.0)` in the UI).
2. Update `use_blueprint.path` and replace the placeholder entity IDs with your own lights and sun phase sensor.
3. Set `fixed_on_time` (for example `"20:00:00"`) if you want a fixed daily turn-on fallback, or omit it / leave it `""` to disable the fixed time trigger.
