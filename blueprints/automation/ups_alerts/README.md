# ups_alerts/

UPS Alerts (NUT) blueprint.

## Current version

**v1** — see [`v1/README_ups_alerts_v1.md`](v1/README_ups_alerts_v1.md)

## Summary

Sends phone notifications for one UPS per automation: power out, power restored (replaces the outage message with the outage duration and battery charge), low battery (high priority) and replace battery, with optional power-out debounce delay and early charge/runtime low-battery thresholds. It triggers on three binary sensors (on battery, low battery, replace battery) and reads optional load, charge and runtime sensors for the message text and threshold checks. `ups_status_package_template.yaml` builds the three binary sensors from a NUT `status_data` sensor.
