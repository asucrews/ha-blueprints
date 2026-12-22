# HAIR Ceiling Fan Remote Sync Examples

Blueprint source:
- `blueprints/automation/hair_ceiling_fan_remote_sync/v1/hair_ceiling_fan_remote_sync.yaml`

Files:
- `living_room_automation.yaml` — generic automation instance syncing 6-speed ceiling fan and light helpers from HAIR handheld remote `event` entities.
- `per_speed_automation.yaml` — generic instance for a remote with per-speed codes on both fan and light buttons (`fan_power_event`, `fan_direction_event`, `light_power_event`, `light_up_event`, `light_down_event`, `light_color_event`, plus `light_level_helper`, `light_color_helper`, `transmitter_entities`, and `echo_guard_seconds`).

How to use:
1. Copy `living_room_automation.yaml` (or `per_speed_automation.yaml`) into a Home Assistant package or `automations.yaml`.
2. Update `use_blueprint.path` (replace the whole path with the installed one, e.g. `asucrews/<filename>.yaml` after a standard GitHub import) and replace the placeholder entity IDs with your HAIR `event` entities and ceiling fan/light helpers (leave any unused light event inputs as `[]` and helper inputs as `""`).
