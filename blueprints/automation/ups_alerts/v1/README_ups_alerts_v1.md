# UPS Alerts (NUT) v1

Sends phone notifications for one UPS: power out, power restored, low battery and replace battery. Create one automation per UPS.

## Files

- `ups_alerts.yaml` — automation blueprint (`v1.0.0`).
- `ups_status_package_template.yaml` — template binary sensors (on battery, low battery, replace battery) built from a NUT `status_data` sensor.
- `CHANGELOG_ups_alerts.md` — version history.

## What the Blueprint Does

- **Triggers** (state, with `from` and `to` set, so startup and `unavailable` / `unknown` changes never fire):
  - `outage`: on battery sensor `off` → `on`.
  - `restored`: on battery sensor `on` → `off`.
  - `low_battery`: low battery sensor `off` → `on` (disabled with `enabled:` when the input is empty).
  - `replace_battery`: replace battery sensor `off` → `on` (disabled when the input is empty).
- **Notifications** (`<name>` is `ups_name`, `<prefix>` is `notification_tag_prefix`):

  | Trigger | Title | Data |
  |---|---|---|
  | `outage` | `Power out (<name>)` | `tag: <prefix>-power` |
  | `restored` | `Power restored (<name>)` | `tag: <prefix>-power` (replaces the outage message) |
  | `low_battery` | `<name> battery low` | `priority: high`, `ttl: 0`, `tag: <prefix>-low-battery` |
  | `replace_battery` | `<name> replace battery` | `tag: <prefix>-replace-battery` |

- **Message text:** outage shows load (W) and runtime left (minutes); restored shows how long the sensor was on and the battery charge; low battery shows charge and runtime. An empty, `unavailable` or `unknown` reading shows `unknown`.
- **Mode:** `queued` (`max: 10`) so every event is handled in order. `max_exceeded` keeps its default warning because a dropped UPS alert is worth a log line.
- **Manual Run:** one `choose` on the trigger id with no default branch, so Run from the UI sends nothing.

## Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `ups_name` | `text` | required | Name used in titles and messages |
| `on_battery_entity` | `entity` (`binary_sensor`) | required | On when the UPS runs on battery |
| `low_battery_entity` | `entity` (`binary_sensor`) | empty | Low battery sensor; empty disables the low battery alert |
| `replace_battery_entity` | `entity` (`binary_sensor`) | empty | Replace battery sensor; empty disables that alert |
| `load_power_entity` | `entity` (`sensor`) | empty | Load in W for the outage text |
| `battery_charge_entity` | `entity` (`sensor`) | empty | Charge in % for the restored and low battery text |
| `battery_runtime_entity` | `entity` (`sensor`) | empty | Runtime left in seconds (NUT `battery.runtime`) |
| `notify_action` | `text` | required | Full notify action name (e.g. `notify.mobile_app_example_phone`) |
| `notification_tag_prefix` | `text` | required | Unique per instance; builds the three tags |
| `extra_conditions` | `condition` | `[]` | Conditions checked before every notification |

## Package template

`ups_status_package_template.yaml` builds the three binary sensors from a NUT `status_data` sensor (space-separated tokens such as `OL CHRG` or `OB DISCHRG`):

- On battery: `OB` token.
- Low battery: `LB` token, or on battery with the charge at or below the low battery setpoint.
- Replace battery: `RB` token.

Copy it into a package and replace `example_ups` / `Example UPS` with your UPS. Use your own sensors instead if you already have them.

## Notes & Limits

- **Unique `notification_tag_prefix` per instance:** a shared tag lets one UPS replace another UPS's notification.
- **Restarts:** the restored message measures time from the sensor's last change. After a Home Assistant restart during an outage that is the restart time, so the duration is understated. An outage that starts while Home Assistant is down sends no power out message (the sensor goes `unavailable` → `on`).
- **No repeats:** low battery and replace battery alert once per `off` → `on`; they do not repeat while the sensor stays `on`.
- **No threshold or delay:** low battery means whatever the low battery sensor says; there is no charge or runtime threshold input and no `for:` debounce.
- **Manual Run does nothing**, by design.
- **Minimum HA version:** `2026.12.1`.

## Setup

1. Make sure you have the three binary sensors (use `ups_status_package_template.yaml` for a NUT UPS).
2. Create an automation from `UPS Alerts (NUT) (1.0.0)` in the Home Assistant UI (or YAML, see `examples/ups_alerts/`).
3. Select the sensors, set `ups_name`, `notify_action` and a unique `notification_tag_prefix`.
