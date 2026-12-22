# Leave and Arm with Checks Examples

Blueprint source:
- `blueprints/script/away_arm_check/v1/away_arm_check.yaml`

Files:
- `leave_home_scripts.yaml` — generic script instance that runs two pre-arm scripts in order, locks two doors, closes a garage door, waits 60 s, and arms the alarm panel in `away` mode (or notifies on failure).

How to use:
1. Copy `leave_home_scripts.yaml` into `scripts.yaml` (or a Home Assistant package).
2. Update `use_blueprint.path` (replace the whole path with the installed one, e.g. `asucrews/<filename>.yaml` after a standard GitHub import) and replace the placeholder entity IDs and display names with your own devices.
