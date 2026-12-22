# HAIR Ceiling Fan Send Examples

Blueprint source:
- `blueprints/script/hair_ceiling_fan_send/v1/hair_ceiling_fan_send.yaml`

Files:
- `living_room_scripts.yaml` — generic script instance for a 6-speed ceiling fan and light with main and backup RF transmitters.
- `per_speed_scripts.yaml` — generic script instance for a remote with per-speed Power, Direction, and Light codes (`main_power_1_button`..`6`, `main_direction_1_button`..`6`, `main_light_on_1_button`..`6`, `main_light_up_1_button`..`6`, `main_light_down_1_button`..`6`, `main_light_color_1_button`..`6`, `speed_helper`, `fallback_speed`, `light_level_helper`, `light_color_helper`).

How to use:
1. Copy `living_room_scripts.yaml` (or `per_speed_scripts.yaml`) into a Home Assistant package or `scripts.yaml` (if pasting directly into `scripts.yaml`, omit the top-level `script:` key and unindent the script block by two spaces).
2. Update `use_blueprint.path` (replace the whole path with the installed one, e.g. `asucrews/<filename>.yaml` after a standard GitHub import) and replace the placeholder entity IDs and names with your own transmitter sensors, HAIR buttons, helpers, and optional notify entity.
