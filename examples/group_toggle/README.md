# Group Toggle Examples

Blueprint source:
- `blueprints/script/group_toggle/v1/group_toggle.yaml`

Files:
- `night_guides_scripts.yaml` — generic script instances for toggling indoor accent lights with warm dim defaults (`brightness_pct: 30`, `color_temp_kelvin: 2200`) and toggling exterior lights with default turn-on behavior (`0`, `0`).

How to use:
1. Copy the desired script entries from `night_guides_scripts.yaml` into `scripts.yaml` (or a Home Assistant package).
2. Update `use_blueprint.path` (replace the whole path with the installed one, e.g. `asucrews/<filename>.yaml` after a standard GitHub import) and replace the placeholder entity IDs with your own lights.
