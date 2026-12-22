# UPS Alerts (NUT)

Implementation documentation for `ups_alerts.yaml` (`v1.1.0`).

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

- **Does:** trigger on three binary sensors, optionally debounce short power outages with `power_out_delay` (including start/reload recovery), optionally send an early low-battery alert via `low_charge_threshold` / `low_runtime_threshold` while on battery, read optional load, charge and runtime sensors for the message text, replace the outage notification with the restored one (shared tag), send low battery at high priority, and ship template binary sensors that build the three triggers from a NUT `status_data` sensor.
- **Does not:** parse NUT status itself, delay replace battery alerts, repeat binary-sensor alerts while a sensor stays on, trigger threshold alerts on reconnect from `unavailable` / `unknown`, or notify when a delay-0 power outage starts while Home Assistant is down.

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
| `battery_runtime_entity` | `entity` (`sensor`) | empty | Runtime left in seconds (outage and low battery text, plus `low_runtime_threshold`); empty shows `unknown` |
| `power_out_delay` | `number` (0–300 s) | `0` | Seconds on battery must stay `on` before Power out (0 disables; suppresses shorter restored alerts) |
| `low_charge_threshold` | `number` (0–100 %) | `0` | Charge percentage at or below which an extra low battery alert is sent while on battery (0 disables) |
| `low_runtime_threshold` | `number` (0–120 min) | `0` | Runtime in minutes at or below which an extra low battery alert is sent while on battery (0 disables) |
| `notify_action` | `text` | required | Full notify action name (e.g. `notify.mobile_app_example_phone`) |
| `notification_tag_prefix` | `text` | required | Unique per instance; tags are `<prefix>-power`, `<prefix>-low-battery`, `<prefix>-replace-battery` |
| `extra_conditions` | `condition` | `[]` | Conditions checked before every notification |

## Behavior

- **Mode:** `queued`, `max: 10`, `max_exceeded` left at the default warning. Each run is one notify call; `queued` never drops an alert.
- **Triggers** (disabled with `enabled:` when an optional input is empty or `0`):
  - `outage` (`power_out_delay` = 0): on battery `off` → `on`.
  - `outage` (`power_out_delay` > 0): on battery `not_from: "on"` → `"on"` with `for: {seconds: power_out_delay}`.
  - `recheck` (`power_out_delay` > 0): `homeassistant` `start` and `automation_reloaded` event.
  - `restored`: on battery `on` → `off`.
  - `low_battery` and `replace_battery`: `off` → `on` (disabled when their entity input is empty).
  - `low_threshold`: template trigger while on battery (`on`) when numeric charge ≤ `low_charge_threshold` or numeric runtime (in min) ≤ `low_runtime_threshold` (for non-empty reading inputs).
- **Conditions:** `extra_conditions` globally, plus branch checks: `restored` requires `power_out_delay` ≤ 0 or outage duration ≥ `power_out_delay`; `recheck` requires on battery `on` for less than `power_out_delay`; `low_threshold` requires `trigger.from_state` not `unavailable` / `unknown` and `low_battery_entity` not already `on`.
- **Actions:** one `choose` on the trigger id with no default branch, so a manual Run sends nothing.
  - `outage` / `recheck`: `Power out (<name>)`, message with load and runtime, `data.tag: <prefix>-power` (`recheck` first waits up to the remaining delay for on battery to leave `on`, then checks it is still `on`).
  - `restored`: `Power restored (<name>)`, message with the time the sensor was on and the battery charge, same tag (replaces the outage message).
  - `low_battery` / `low_threshold`: `<name> battery low`, message with charge and runtime (`low_threshold` names `charge at or below <N>%` or `runtime at or below <N> min`, naming charge if both are met), `priority: high`, `ttl: 0`, `tag: <prefix>-low-battery`.
  - `replace_battery`: `<name> replace battery`, `tag: <prefix>-replace-battery`.
- **Readings:** `has_value()` guards every sensor; an empty input, `unavailable` or `unknown` shows `unknown`.
- **Restarts & reloads:** when `power_out_delay` is `0`, there are no `for:` timers or waits, so no recovery is needed; after a restart during an outage the restored duration counts from the restart, and an outage that starts while Home Assistant is down sends no power out message. When `power_out_delay` > 0, `recheck` recovers a pending delay after a Home Assistant restart or an automation reload (which can send a second Power out with the same tag if the `for:` timer survived the reload or after an `unavailable` hop).

## Setup Order

1. Create the three binary sensors (copy `ups_status_package_template.yaml` into a package for a NUT UPS, or use your own).
2. Install `blueprints/automation/ups_alerts/v1/ups_alerts.yaml`.
3. Create an automation from `UPS Alerts (NUT) (1.1.0)` per UPS, with a unique `notification_tag_prefix`.
4. Test by setting the template binary sensors in Developer Tools > States (on, then back to off) and reading the traces.
