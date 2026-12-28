# Restart Smart Bulb Mode Examples

Blueprint source:
- `blueprints/script/restart_smart_bulb_mode/v1/restart_smart_bulb_mode.yaml`

Files:
- `restart_smart_bulb_mode_scripts.yaml` — pre and post hook scripts for the Restart Hooks integration (two example switches, one per model, with example bulbs). Replace every entity with a real switch, SBM select and bulb from the same device.

How to use:
1. Create the `input_text` helper (max length 255, no `initial`).
2. Copy `restart_smart_bulb_mode_scripts.yaml` into `scripts.yaml` (or a Home Assistant package).
3. Update `use_blueprint.path` (replace the whole path with the installed one, e.g. `asucrews/<filename>.yaml` after a standard GitHub import) and the `switches` entries.
