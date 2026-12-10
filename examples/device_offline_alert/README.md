# Device Offline Alert Examples

Blueprint source:
- `blueprints/automation/device_offline_alert/v1/device_offline_alert.yaml`

Files:
- `water_monitor_automation.yaml` — monitors a status sensor expecting state `connected` (`offline_rule: state_is_not`), notifying after 10 minutes with a templated message.
- `energy_monitor_automation.yaml` — monitors a numeric power sensor for `unavailable`/`unknown` (`offline_rule: no_valid_value`), notifying after 10 minutes.

How to use:
1. Copy one of the example files into your Home Assistant automations or package configuration (or create an automation from `Device Offline Alert (1.0.2)` in the UI).
2. Update `use_blueprint.path` (replace the whole path with the installed one, e.g. `asucrews/<filename>.yaml` after a standard GitHub import) and replace the placeholder entity IDs and `notify_action` with your own device entity and mobile app notify action.
3. Give each device automation a unique `notification_tag` (a shared tag lets one device's recovery clear another device's alert).
