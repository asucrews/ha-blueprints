# Door Open Light Examples

Blueprint source:
- `blueprints/automation/door_open_light/v1/door_open_light.yaml`

Files:
- `example_door_open_light_automation.yaml` — one automation instance using placeholder entities.

How to use:
1. Copy `example_door_open_light_automation.yaml` into your automations. Replace the WHOLE `use_blueprint.path` with the installed path (for a standard GitHub import: `asucrews/door_open_light.yaml`), and replace the placeholder entities.
2. Add one instance per door or room. Leave `night_entity` empty to run at any time, or add `extra_conditions` (for example a time range) to limit when it runs.
