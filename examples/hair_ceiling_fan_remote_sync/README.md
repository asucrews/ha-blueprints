# HAIR Ceiling Fan Remote Sync Examples

Blueprint source:
- `blueprints/automation/hair_ceiling_fan_remote_sync/v1/hair_ceiling_fan_remote_sync.yaml`

Files:
- `living_room_automation.yaml` — generic automation instance syncing 6-speed ceiling fan and light helpers from HAIR handheld remote `event` entities.
- `per_speed_automation.yaml` — generic instance for a remote with a different Power and Direction code per fan speed (lists of `fan_power_event` / `fan_direction_event`).

How to use:
1. Copy `living_room_automation.yaml` into a Home Assistant package or `automations.yaml`.
2. Update `use_blueprint.path` (replace the whole path with the installed one, e.g. `asucrews/<filename>.yaml` after a standard GitHub import) and replace the placeholder entity IDs with your HAIR `event` entities and ceiling fan helpers (omit or leave `light_power_event: []` and `light_brightness_helper: ""` if not syncing a light).
