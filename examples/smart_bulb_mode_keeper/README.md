# Smart Bulb Mode Keeper Examples

Blueprint source:
- `blueprints/automation/smart_bulb_mode_keeper/v1/smart_bulb_mode_keeper.yaml`

Files:
- `example_smart_bulb_mode_keeper_automation.yaml` — one automation instance using placeholder entities.

How to use:
1. Copy `example_smart_bulb_mode_keeper_automation.yaml` into your automations. Replace the WHOLE `use_blueprint.path` with the installed path (for a standard GitHub import: `asucrews/smart_bulb_mode_keeper.yaml`), and replace the placeholder entities.
2. Add one instance per switch. Leave `node_status`, `ping_button`, `bulbs`, `bulb_groups` and `busy_entities` empty if you do not have them.
3. To keep a switch out of smart bulb mode on purpose, turn its automation off.
