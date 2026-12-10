# Curtains & Blinds Examples

Blueprint source:
- `blueprints/automation/curtains_and_blinds/v1/curtains_and_blinds.yaml`

No companion package template or helper entities are required.

Files:
- `living_room_automation.yaml` — generic automation instance controlling living room curtains and tilt-only blinds on a weekday/weekend morning schedule, closing at civil sunset, sending up to 3 total attempts (`0`, `7.5`, and `15` minutes with a `00:07:30` interval), and skipping morning open when a home alarm panel is `armed_away`, `unknown`, or `unavailable`.

How to use:
1. Copy `living_room_automation.yaml` into your Home Assistant automations configuration (or create an automation from `Curtains & Blinds (1.0.1)` in the UI).
2. Update `use_blueprint.path` (replace the whole path with the installed one, e.g. `asucrews/<filename>.yaml` after a standard GitHub import) and replace the placeholder entity IDs (`cover.living_room_curtains`, `cover.living_room_blinds`, `binary_sensor.workday`, `alarm_control_panel.home_alarm`) and times with your own.
3. Adjust `blind_open_tilt`, `close_sun_elevation`, `blind_close_tilt`, **Retries (optional)** (`retry_count`, `retry_interval`), and **Controls & Gating (optional)** (`automation_override`, `blocking_entities`, `extra_conditions`, `open_conditions`) as needed.
