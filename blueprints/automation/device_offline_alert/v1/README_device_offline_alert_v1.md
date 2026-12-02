# Device Offline Alert v1

Monitors an entity for a sustained offline state, sends a tagged mobile notification after a continuous offline duration, clears the notification on recovery, and recovers cleanly across Home Assistant restarts and automation reloads.

## Files

- `device_offline_alert.yaml` — automation blueprint (`v1.0.0`).
- `CHANGELOG_device_offline_alert.md` — version history.

## What the Blueprint Does

- **Offline detection (`offline_rule`):**
  - `no_valid_value` (default): offline when `not has_value(monitored_entity)` (`unavailable` or `unknown`); online when `has_value(monitored_entity)`.
  - `state_is_not`: offline when `not is_state(monitored_entity, online_state)` (including `unavailable` or `unknown`); online when `is_state(monitored_entity, online_state)`.
- **Mode (`restart`):** Any new `offline`, `online`, or `init` trigger supersedes an active run—most importantly cancelling a pending `init` wait if the device comes back online or another reload occurs.
- **Triggers & Actions:**
  1. **`offline` (template trigger with `for: offline_duration`):** Refreshes `state` and calls `notify_action` with `notification_title`, `notification_message`, and `data.tag`.
  2. **`online` (complementary template trigger):** Calls `notify_action` with `message: clear_notification` and the same `data.tag`.
  3. **`init` (`homeassistant` `start` and `event` `automation_reloaded`):** Because Home Assistant `for:` timers do not survive restarts or automation reloads, `init` evaluates whether the entity is currently offline:
     - **If offline:** runs `wait_template` for the online condition up to `offline_duration`. If the wait times out (`not wait.completed`), it refreshes `state` and sends the offline notification; if the device recovers before the timeout (`wait.completed`), it sends `clear_notification` with `notification_tag`.
     - **If online:** sends `clear_notification` with `notification_tag` to clear any stale alert from when the device recovered while Home Assistant was down (clearing a missing tag is harmless).

## Message Template Variables

`notification_message` (and `notification_title`) can be static text or Jinja templates with these variables available at send time:

- `entity_id` — the configured `monitored_entity`.
- `state` — the live `states(entity_id)` evaluated right before sending the notification (including after an `init` wait times out).
- `minutes` — `offline_duration` converted to minutes (integer when evenly divisible by 60 s, otherwise rounded to 1 decimal place).

## Notes & Limits

- **Unique `notification_tag` per instance:** `notification_tag` is required and must be unique per automation instance, because a shared tag lets one device's recovery clear another device's alert.
- **`clear_notification` format:** Uses the Home Assistant Companion App `message: clear_notification` + `data.tag` convention. Notification services that do not support `clear_notification` will deliver `"clear_notification"` literally or reject it.
- **Restart/reload timing:** If a device went offline 8 minutes before a restart with a 10-minute `offline_duration`, `init` starts a fresh 10-minute wait from startup/reload because prior `for:` timer progress is not persisted by Home Assistant. Likewise, if automations are reloaded (`automation_reloaded`) while a device is already offline (even after an earlier alert), `init` waits `offline_duration` and re-alerts with the same tag—matching the behavior of the original hand-written automations.
- **Minimum HA version:** `2024.10.0`.

## Key Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `monitored_entity` | `entity` | required | Entity to monitor for online/offline state |
| `offline_rule` | `select` | `no_valid_value` | `no_valid_value` (`unavailable`/`unknown`) or `state_is_not` |
| `online_state` | `text` | `connected` | Expected online state when `offline_rule` is `state_is_not` |
| `offline_duration` | `duration` | `00:10:00` | Continuous offline time before alerting (and `init` timeout) |
| `notify_action` | `text` | required | Full notify action name (e.g. `notify.mobile_app_example_phone`) |
| `notification_title` | `text` | `Device offline` | Offline notification title |
| `notification_message` | `text` (multiline) | `{{ entity_id }} has been offline for {{ minutes }}+ minutes (status: {{ state }}).` | Notification body (supports templates) |
| `notification_tag` | `text` | required | Unique tag per instance used to update and clear the notification (a shared tag lets one device's recovery clear another device's alert) |

## Setup

1. Create an automation from `Device Offline Alert (1.0.0)` in the Home Assistant UI (or YAML).
2. Select `monitored_entity`, choose `offline_rule` (and `online_state` if using `state_is_not`), and set `offline_duration`.
3. Set `notify_action` to your full notify action name (e.g. `notify.mobile_app_example_phone`), configure a unique `notification_tag` per instance, and customize title and message.
