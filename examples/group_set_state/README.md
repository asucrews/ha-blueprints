# Set Group State Examples

Blueprint source:
- `blueprints/script/group_set_state/v1/group_set_state.yaml`

Files:
- `room_group_scripts.yaml` — generic script instances for turning all indoor lights off unconditionally (`only_opposite: false`) and turning ceiling fans off only when currently on (`only_opposite: true`).

How to use:
1. Copy the desired script entries from `room_group_scripts.yaml` into `scripts.yaml` (or a Home Assistant package).
2. Update `use_blueprint.path` (replace the whole path with the installed one, e.g. `asucrews/<filename>.yaml` after a standard GitHub import) and replace the placeholder entity IDs with your own entities.
