# State Announcement Examples

Blueprint source:
- `blueprints/automation/state_announcement/v1/state_announcement.yaml`

Files:
- `front_door_lock_automation.yaml` — speaks unlock and lock messages for a `lock` entity on a speaker group.
- `garage_door_automation.yaml` — speaks open and closed messages for a `binary_sensor` door entity on a speaker group.

How to use:
1. Copy an example into your Home Assistant automations configuration (or create an automation from `State Announcement (1.0.0)` in the UI).
2. Update `use_blueprint.path` (replace the whole path with the installed one, e.g. `asucrews/<filename>.yaml` after a standard GitHub import) and replace the placeholder entity IDs (`lock.front_door_example`, `binary_sensor.garage_door_example`, `tts.piper`, `media_player.example_speakers`) with your own entities.
3. Leave `state_b` and `message_b` empty if you only want to announce a single state.
