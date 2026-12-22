# CHANGELOG — Leave and arm with checks

## v1.0.0

Initial release.

- Script blueprint (`mode: single`, `max_exceeded: silent`) to run optional `pre_scripts` sequentially (awaiting each via `repeat.for_each` and templated `action`), lock `locks`, close `covers`, wait up to `check_timeout` for confirmation, and arm `alarm_panel` in `away`, `home`, or `night` mode.
- Aborts arming and reports every unsecured lock/cover (including `unavailable`/`unknown` entities) via `persistent_notification.create` and optional `notify.send_message` (`continue_on_error: true`).
- Supports optional `display_names` (`entity_id` → label) with automatic fallback to entity `friendly_name` or `entity_id`.
