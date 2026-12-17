# UPS Alerts (NUT)

Implementation documentation for `ups_alerts.yaml` (`v1.0.0`).

## Source

- Blueprint: `blueprints/automation/ups_alerts/v1/ups_alerts.yaml`
- Package template: `blueprints/automation/ups_alerts/v1/ups_status_package_template.yaml`
- Blueprint README: `blueprints/automation/ups_alerts/v1/README_ups_alerts_v1.md`
- Changelog: `blueprints/automation/ups_alerts/v1/CHANGELOG_ups_alerts.md`
- Runtime test: `tests/ups_alerts_runtime.py`
- Examples:
  - `examples/ups_alerts/example_ups_automation.yaml`
  - `examples/ups_alerts/packages/example_ups.yaml`

## Scope

Sends phone notifications for one UPS: power out, power restored, low battery and replace battery. One automation instance per UPS.

- **Does:** trigger on three binary sensors, read optional load, charge and runtime sensors for the message text, replace the outage notification with the restored one (shared tag), send low battery at high priority, and ship template binary sensors that build the three triggers from a NUT `status_data` sensor.
- **Does not:** parse NUT status itself, apply a charge or runtime threshold, debounce short outages, repeat alerts while a sensor stays on, or notify when a power outage starts while Home Assistant is down.

## Min HA Version

`2026.12.1`.

## Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `ups_name` | `text` | required | Name used in titles and messages |
| `on_battery_entity` | `entity` (`binary_sensor`) | required | On when the UPS runs on battery |
| `low_battery_entity` | `entity` (`binary_sensor`) | empty | Low battery sensor; empty disables that trigger |
| `replace_battery_entity` | `entity` (`binary_sensor`) | empty | Replace battery sensor; empty disables that trigger |
| `load_power_entity` | `entity` (`sensor`) | empty | Load in W (outage text); empty shows `unknown` |
| `battery_charge_entity` | `entity` (`sensor`) | empty | Charge in % (restored and low battery text); empty shows `unknown` |
| `battery_runtime_entity` | `entity` (`sensor`) | empty | Runtime left in seconds (outage and low battery text); empty shows `unknown` |
| `notify_action` | `text` | required | Full notify action name (e.g. `notify.mobile_app_example_phone`) |
| `notification_tag_prefix` | `text` | required | Unique per instance; tags are `<prefix>-power`, `<prefix>-low-battery`, `<prefix>-replace-battery` |
| `extra_conditions` | `condition` | `[]` | Conditions checked before every notification |

## Behavior

- **Mode:** `queued`, `max: 10`, `max_exceeded` left at the default warning. Each run is one notify call; `queued` never drops an alert.
- **Triggers** (state, `from` / `to` set): `outage` (on battery `off` → `on`), `restored` (`on` → `off`), `low_battery` and `replace_battery` (`off` → `on`, disabled with `enabled:` when their input is empty).
- **Conditions:** `extra_conditions` only.
- **Actions:** one `choose` on the trigger id with no default branch, so a manual Run sends nothing.
  - `outage`: `Power out (<name>)`, message with load and runtime, `data.tag: <prefix>-power`.
  - `restored`: `Power restored (<name>)`, message with the time the sensor was on and the battery charge, same tag (replaces the outage message).
  - `low_battery`: `<name> battery low`, message with charge and runtime, `priority: high`, `ttl: 0`, `tag: <prefix>-low-battery`.
  - `replace_battery`: `<name> replace battery`, `tag: <prefix>-replace-battery`.
- **Readings:** `has_value()` guards every sensor; an empty input, `unavailable` or `unknown` shows `unknown`.
- **Restarts:** no `for:` timers or waits, so no recovery is needed. After a restart during an outage the restored duration counts from the restart, and an outage that starts while Home Assistant is down sends no power out message.

## Setup Order

1. Create the three binary sensors (copy `ups_status_package_template.yaml` into a package for a NUT UPS, or use your own).
2. Install `blueprints/automation/ups_alerts/v1/ups_alerts.yaml`.
3. Create an automation from `UPS Alerts (NUT) (1.0.0)` per UPS, with a unique `notification_tag_prefix`.
4. Test by setting the template binary sensors in Developer Tools > States (on, then back to off) and reading the traces.
