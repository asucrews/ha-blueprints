# README — camera_person_alert v1

**Blueprint:** `camera_person_alert.yaml`
**Version:** 1.3.2
**Domain:** automation
**Path:** `blueprints/automation/camera_person_alert/v1/camera_person_alert.yaml`
**Changelog:** `blueprints/automation/camera_person_alert/v1/CHANGELOG_camera_person_alert.md`
**Min HA version:** 2026.12.1

---

## Overview

Sends a high-priority Home Assistant Companion app notification with a camera snapshot when a Reolink person `binary_sensor` transitions from `off` to `on`, gated by always-on mode, an optional alarm control panel, nighttime (`sun.sun` below horizon), and/or a daily time window.

---

## How It Works

- **Trigger:** `state` trigger on `person_sensor` (`off` → `on`), ignoring `unavailable`/`unknown` flaps.
- **Gating (OR):** Passes when `alert_always` is enabled, OR `alarm_panel` is configured and in `armed_states` (`unknown`/`unavailable` fails), OR `alert_at_night` is enabled and `sun.sun` is `below_horizon`, OR `alert_time_start`/`alert_time_end` form a valid window containing the current local time (wraps past midnight when `start > end`).
- **Recipients:** Resolves the deduplicated union of `mobile_app` devices carrying `notify_label` and devices selected in `notify_device`. Stops early if no recipients resolve. Computes `ambiguous_notify_slugs` across all `mobile_app` devices (`integration_entities('mobile_app') | map('device_id') | reject('none') | unique`) before sending and skips any recipient whose `mobile_app` device name is missing/empty or whose `slugify` slug is shared by more than one `mobile_app` device (other recipients still receive the alert). Companion device names must be unique after `slugify` because duplicate slugs share one `notify.mobile_app_<slug>` action; to fix a collision, rename the device in the Companion app (**Settings > Companion app > device name**) and restart the app. Only use devices that receive Companion app notifications; a device without push support stops the remaining sends for that alert.
- **Snapshot & Notification:** Saves a rolling snapshot to `/media/camera_alerts/<camera_object_id>.jpg` (`continue_on_error: true`, requires `/media` in `allowlist_external_dirs`) using `snapshot_camera` when set or `camera` otherwise, then notifies each valid recipient with a cache-busted image URL, Android/iOS tap-to-open camera metadata, and `tag: camera-person-<camera_entity>` (using the full camera entity ID so cameras in different domains or integrations with the same object ID do not replace each other's alerts).
- **Cooldown:** Runs in `mode: single` (`max_exceeded: silent`) with a trailing `cooldown_minutes` delay so repeated detections on the same camera are throttled without helper entities.

---

## Inputs

- **Required Entities:** `person_sensor` (Reolink `binary_sensor`), `camera`, `snapshot_camera` (optional), `camera_name` (optional), `notify_label` (optional `label`; `mobile_app` device names must be unique after `slugify`), `notify_device` (optional `mobile_app` devices; names must be unique after `slugify`).
- **Alert Gating:** `alert_always` (`false`), `alarm_panel` (optional), `armed_states` (`armed_away`, `armed_home`), `alert_at_night` (`true`), `alert_time_start` / `alert_time_end` (optional daily window).
- **Cooldown:** `cooldown_minutes` (default `2`, `0–30`).

---

## Related Docs

- `blueprints/automation/camera_person_alert/v1/CHANGELOG_camera_person_alert.md`
- `docs/blueprints/camera_person_alert.md`
