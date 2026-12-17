# UPS Alerts Examples

Blueprint source:
- `blueprints/automation/ups_alerts/v1/ups_alerts.yaml`

Companion package template:
- `blueprints/automation/ups_alerts/v1/ups_status_package_template.yaml`

Files:
- `example_ups_automation.yaml` — one automation instance using placeholder sensors and notify action.
- `packages/example_ups.yaml` — the template binary sensors (on battery, low battery, replace battery) the instance triggers on, built from a NUT `status_data` sensor.

How to use:
1. Copy `packages/example_ups.yaml` into your packages folder and replace `example_ups` with your UPS (or use your own binary sensors).
2. Copy `example_ups_automation.yaml` into your automations. Replace the WHOLE `use_blueprint.path` with the installed path (for a standard GitHub import: `asucrews/ups_alerts.yaml`), and replace the placeholder entities and `notify_action`.
3. Give each UPS automation a unique `notification_tag_prefix`.
