# Scheduled Device Restart Examples

Blueprint source:
- `blueprints/automation/scheduled_device_restart/v1/scheduled_device_restart.yaml`

Files:
- `example_scheduled_device_restart_automation.yaml` — presses two example restart buttons one at
  a time each morning, notifying with a templated summary if either misbehaves.

How to use:
1. Copy `example_scheduled_device_restart_automation.yaml` into your automations. Replace the WHOLE `use_blueprint.path` with the installed one (for a standard GitHub import: `asucrews/scheduled_device_restart.yaml`), and replace the placeholder entities.
2. Set `notify_action` to your full mobile app notify action and give each instance a unique `notification_tag` (a shared tag lets one instance's report replace another's).
3. Test with the automation's Run action during the day and read the trace.
