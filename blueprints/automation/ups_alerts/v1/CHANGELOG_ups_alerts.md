# CHANGELOG — UPS Alerts (NUT)

## v1.1.0

Add optional power-out debounce delay and early low-battery charge/runtime thresholds (all `0` / off by default so existing automations behave identically to `v1.0.0`).

- Added collapsed **Delay and thresholds (optional)** input section with `power_out_delay` (0–300 s), `low_charge_threshold` (0–100 %), and `low_runtime_threshold` (0–120 min), all defaulting to `0`.
- When `power_out_delay` > 0, `outage` uses `not_from: "on"` → `"on"` with `for: {seconds: !input power_out_delay}`, `restored` only sends if the sensor was `on` for at least `power_out_delay` seconds, and `recheck` triggers (`homeassistant` `start` and `automation_reloaded`) wait out the remaining delay and send Power out if still `on`.
- Added `low_threshold` template trigger (enabled when a threshold > 0 has its reading sensor set) to fire while on battery (`on`) when numeric charge ≤ `low_charge_threshold` or numeric runtime ≤ `low_runtime_threshold`. Skipped on reconnect from `unavailable` / `unknown` and when `low_battery_entity` is already `on`.
- Threshold alerts use title `<name> battery low`, `priority: high`, `ttl: 0`, and `<prefix>-low-battery`, naming which limit was reached (charge if both are met) followed by the readings line.
- Updated `HOW IT WORKS`, `KNOWN LIMITS (v1.1.0)`, docs, examples, and runtime tests.

## v1.0.0

Initial release.

- Notifies for one UPS per automation instance: power out, power restored, low battery and replace battery.
- Triggers on `off` → `on` / `on` → `off` edges of three binary sensors (on battery required; low battery and replace battery optional and switched off with `enabled:` when empty), so startup and `unavailable` / `unknown` changes never fire.
- Optional load, charge and runtime sensors fill in the message text; an empty, `unavailable` or `unknown` reading shows `unknown`. Runtime is read in seconds.
- Power out and power restored share the tag `<prefix>-power` so the restored message replaces the outage message; low battery sends `priority: high` and `ttl: 0` with `<prefix>-low-battery`; replace battery uses `<prefix>-replace-battery`. `notification_tag_prefix` is required and must be unique per instance.
- `mode: queued` (`max: 10`) so every event is handled in order; a manual Run sends nothing.
- `extra_conditions` input for optional gating.
- Ships `ups_status_package_template.yaml`: template binary sensors (on battery, low battery, replace battery) built from a NUT `status_data` sensor.
