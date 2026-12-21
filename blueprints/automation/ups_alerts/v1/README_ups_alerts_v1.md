# UPS Alerts (NUT) v1

Sends phone notifications for one UPS: power out, power restored, low battery and replace battery. Create one automation per UPS.

## Files

- `ups_alerts.yaml` — automation blueprint (`v1.1.0`).
- `ups_status_package_template.yaml` — template binary sensors (on battery, low battery, replace battery) built from a NUT `status_data` sensor.
- `CHANGELOG_ups_alerts.md` — version history.

## What the Blueprint Does

- **Triggers** (switched off with `enabled:` when an optional input is empty or `0`):
  - `outage` (`power_out_delay` = 0): on battery sensor `off` → `on` (startup and `unavailable` / `unknown` changes never fire).
  - `outage` (`power_out_delay` > 0): on battery sensor transitions to `on` (`not_from: "on"`) and stays `on` for `power_out_delay` seconds.
  - `recheck` (`power_out_delay` > 0): `homeassistant` `start` and `automation_reloaded` events. If the on battery sensor is `on` for less than `power_out_delay`, waits for the remaining delay and sends `Power out` if still `on`.
  - `restored`: on battery sensor `on` → `off`. When `power_out_delay` > 0, sends only if the sensor was `on` for at least `power_out_delay` seconds.
  - `low_battery`: low battery sensor `off` → `on` (optional).
  - `low_threshold`: template trigger while on battery (`on`) when numeric charge ≤ `low_charge_threshold` (%) or numeric runtime ≤ `low_runtime_threshold` (min). Skipped on reconnect from `unavailable` / `unknown` and when `low_battery_entity` is already `on`.
  - `replace_battery`: replace battery sensor `off` → `on` (optional).
- **Notifications** (`<name>` is `ups_name`, `<prefix>` is `notification_tag_prefix`):

  | Trigger | Title | Data |
  |---|---|---|
  | `outage` / `recheck` | `Power out (<name>)` | `tag: <prefix>-power` |
  | `restored` | `Power restored (<name>)` | `tag: <prefix>-power` (replaces the outage message) |
  | `low_battery` / `low_threshold` | `<name> battery low` | `priority: high`, `ttl: 0`, `tag: <prefix>-low-battery` |
  | `replace_battery` | `<name> replace battery` | `tag: <prefix>-replace-battery` |

- **Message text:** outage shows load (W) and runtime left (minutes); restored shows how long the sensor was on and the battery charge; low battery shows charge and runtime (`low_threshold` names which limit was reached, naming charge if both are met). An empty, `unavailable` or `unknown` reading shows `unknown`.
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
| `power_out_delay` | `number` (0–300 s) | `0` | Seconds on battery must stay `on` before Power out (0 disables) |
| `low_charge_threshold` | `number` (0–100 %) | `0` | Extra low battery alert at or below this charge while on battery (0 disables) |
| `low_runtime_threshold` | `number` (0–120 min) | `0` | Extra low battery alert at or below this runtime while on battery (0 disables) |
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
- **Restarts & reloads:** the restored message measures time from the sensor's last change. After a Home Assistant restart during an outage that is the restart time, so the duration is understated. When `power_out_delay` is `0`, an outage that starts while Home Assistant is down sends no power out message (the sensor goes `unavailable` → `on`). When `power_out_delay` > 0, `recheck` triggers on start and `automation_reloaded` finish any pending delay.
- **No repeats on binary sensors:** low battery and replace battery sensors alert once per `off` → `on`; they do not repeat while the sensor stays `on`.
- **Delay limits (when `power_out_delay` > 0):**
  - Set `power_out_delay` longer than the UPS polling interval, or it filters almost nothing.
  - Power out arrives later by the delay, plus up to one polling interval.
  - If the sensor hops through `unavailable` after Power out and power returns within the delay after that hop, Power restored is not sent and the Power out notification stays (at delay 0, `on` → `unavailable` → `off` also misses it).
  - Power out can be sent again for the same outage after a hop through `unavailable`, a Home Assistant restart, or an automation reload during the delay (the same tag replaces the first one).
  - Turning the automation off and on during the delay loses that Power out alert.
- **Threshold limits (when charge/runtime thresholds > 0):**
  - Runtime estimates jitter, so `low_runtime_threshold` can alert more than once per outage (`low_charge_threshold` is steadier).
  - A reconnect from `unavailable` or `unknown` cannot trigger a threshold alert.
  - If both a threshold and `low_battery_entity` fire during an outage (threshold first), up to two notifications are sent with the same tag.
- **`extra_conditions`:** checked per notification, so they can block Power out and still let Power restored through.
- **Manual Run does nothing**, by design.
- **Minimum HA version:** `2026.12.1`.

## Setup

1. Make sure you have the three binary sensors (use `ups_status_package_template.yaml` for a NUT UPS).
2. Create an automation from `UPS Alerts (NUT) (1.1.0)` in the Home Assistant UI (or YAML, see `examples/ups_alerts/`).
3. Select the sensors, set `ups_name`, `notify_action` and a unique `notification_tag_prefix`.
