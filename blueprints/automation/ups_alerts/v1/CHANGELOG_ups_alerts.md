# CHANGELOG — UPS Alerts (NUT)

## v1.0.0

Initial release.

- Notifies for one UPS per automation instance: power out, power restored, low battery and replace battery.
- Triggers on `off` → `on` / `on` → `off` edges of three binary sensors (on battery required; low battery and replace battery optional and switched off with `enabled:` when empty), so startup and `unavailable` / `unknown` changes never fire.
- Optional load, charge and runtime sensors fill in the message text; an empty, `unavailable` or `unknown` reading shows `unknown`. Runtime is read in seconds.
- Power out and power restored share the tag `<prefix>-power` so the restored message replaces the outage message; low battery sends `priority: high` and `ttl: 0` with `<prefix>-low-battery`; replace battery uses `<prefix>-replace-battery`. `notification_tag_prefix` is required and must be unique per instance.
- `mode: queued` (`max: 10`) so every event is handled in order; a manual Run sends nothing.
- `extra_conditions` input for optional gating.
- Ships `ups_status_package_template.yaml`: template binary sensors (on battery, low battery, replace battery) built from a NUT `status_data` sensor.
