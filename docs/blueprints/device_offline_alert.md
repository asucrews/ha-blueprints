# Device Offline Alert

Implementation documentation for `device_offline_alert.yaml` (`v1.0.2`).

## Source

- Blueprint: `blueprints/automation/device_offline_alert/v1/device_offline_alert.yaml`
- Blueprint README: `blueprints/automation/device_offline_alert/v1/README_device_offline_alert_v1.md`
- Changelog: `blueprints/automation/device_offline_alert/v1/CHANGELOG_device_offline_alert.md`
- Examples:
  - `examples/device_offline_alert/water_monitor_automation.yaml`
  - `examples/device_offline_alert/energy_monitor_automation.yaml`

## Scope

Monitors a single entity for a sustained offline state, sends a tagged mobile notification after `offline_duration`, clears the notification automatically when the device recovers, and handles Home Assistant restarts and automation reloads where `for:` timers are lost.

- **Does:** Support both `no_valid_value` (`unavailable`/`unknown`) and `state_is_not` (custom expected online state such as `connected`), survive restarts/reloads via `init` triggers with a `wait_template` fallback, clear notifications via `clear_notification` + `tag`, and expose `entity_id`, live `state`, and `minutes` to notification message templates.
- **Does not:** Monitor multiple unrelated entities in one automation instance (create one instance per device/tag), or handle non-Companion-App notification services that do not recognize `message: clear_notification`.

## Min HA Version

`2026.12.1` (the features used need at least `2024.10.0`: it uses `triggers:`/`actions:` automation syntax and `action:` sequence steps).

## Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `monitored_entity` | `entity` | required | Entity whose state indicates online/offline status |
| `offline_rule` | `select` | `no_valid_value` | `no_valid_value` (`unavailable`/`unknown`) or `state_is_not` |
| `online_state` | `text` | `connected` | Expected online state when `offline_rule` is `state_is_not` |
| `offline_duration` | `duration` | `00:10:00` | Continuous offline time before notifying (also `init` wait timeout) |
| `notify_action` | `text` | required | Full notify action name (e.g. `notify.mobile_app_example_phone`) |
| `notification_title` | `text` | `Device offline` | Title for the offline notification |
| `notification_message` | `text` (multiline) | `{{ entity_id }} has been offline for {{ minutes }}+ minutes (status: {{ state }}).` | Notification body; supports templates using `entity_id`, `state`, and `minutes` |
| `notification_tag` | `text` | required | Unique tag per instance used to replace and clear the notification (a shared tag lets one device's recovery clear another device's alert) |

## Behavior

- **Unique tag requirement:** `notification_tag` is required and must be unique per instance, because a shared tag lets one device's recovery clear another device's alert.

- **Mode:** `restart` — ensures a newer `online`, `offline`, or `init` trigger supersedes an active `init` wait (for example, if the device reconnects during the startup wait, the `online` trigger cancels the wait and clears the notification immediately).
- **Triggers:**
  - `offline` (`template` with `for: offline_duration`): `not is_state(monitored_entity, online_state | string)` when `offline_rule == 'state_is_not'`, else `not has_value(monitored_entity)`.
  - `online` (`template`): complementary `is_state(...)` or `has_value(...)`.
  - `init` (`homeassistant` `start` and `event` `automation_reloaded`).
- **Actions:**
  1. **`offline`:** Refreshes `state` (`states(entity_id)`) and calls `{{ notify_service }}` with `title`, `message`, and `data.tag`.
  2. **`online`:** Calls `{{ notify_service }}` with `message: clear_notification` and `data.tag`.
  3. **`init`:** Checks whether the entity is currently offline:
     - **If offline:** waits via `wait_template` for the online condition up to `offline_duration` (`continue_on_timeout: true`):
       - If `not wait.completed` (timed out still offline): refreshes `state` and sends the offline notification.
       - Else (recovered within `offline_duration`): sends `clear_notification` with `data.tag`.
     - **If online:** sends `clear_notification` with `data.tag` so any stale notification is cleared if the device recovered while Home Assistant was down (clearing an absent tag is harmless).

## Why Restart and Reload Init Is Needed

Home Assistant does not persist active `for:` timers across a core restart or an automation reload (`automation_reloaded`). Without an `init` check, a device that is already offline when Home Assistant starts or reloads would never cross the false-to-true edge of the `offline` template trigger, so no offline alert would ever be sent until it bounced online and offline again. Adding `init` triggers with a bounded `wait_template` guarantees that a device offline across a restart/reload still triggers an alert after `offline_duration` (or clears any stale alert if it comes back before the timeout or was already online when Home Assistant started). Note that an automation reload while the device is still offline also starts a fresh `offline_duration` wait and re-alerts with the same tag, matching the behavior of the original hand-written automations.

## Setup Order

1. Install `blueprints/automation/device_offline_alert/v1/device_offline_alert.yaml`.
2. Create an automation from `Device Offline Alert (1.0.2)` (or a package `use_blueprint` entry).
3. Bind `monitored_entity`, select `offline_rule` (and `online_state` if using `state_is_not`), set `offline_duration`, and configure `notify_action`, `notification_title`, `notification_message`, and `notification_tag`.
