# README — camera_person_alert v1

**Blueprint:** `camera_person_alert.yaml`
**Version:** 1.3.0
**Domain:** automation
**Path:** `blueprints/automation/camera_person_alert/v1/camera_person_alert.yaml`
**Min HA version:** 2024.10.0

---

## Overview

Sends a high-priority Home Assistant Companion app notification with a camera snapshot when a Reolink person `binary_sensor` transitions from `off` to `on`, gated by always-on mode, an optional alarm control panel, nighttime (`sun.sun` below horizon), and/or a daily time window.

---

## How It Works

- **Trigger:** `state` trigger on `person_sensor` (`off` → `on`), ignoring `unavailable`/`unknown` flaps.
- **Gating (OR):** Passes when `alert_always` is enabled, OR `alarm_panel` is configured and in `armed_states` (`unknown`/`unavailable` fails), OR `alert_at_night` is enabled and `sun.sun` is `below_horizon`, OR `alert_time_start`/`alert_time_end` form a valid window containing the current local time (wraps past midnight when `start > end`).
- **Recipients:** Resolves the deduplicated union of `mobile_app` devices carrying `notify_label` and devices selected in `notify_device`. Stops early if no recipients resolve.
- **Snapshot & Notification:** Saves a rolling snapshot to `/media/camera_alerts/<camera_object_id>.jpg` (`continue_on_error: true`, requires `/media` in `allowlist_external_dirs`) using `snapshot_camera` when set or `camera` otherwise, then notifies each recipient with a cache-busted image URL and Android/iOS tap-to-open camera metadata.
- **Cooldown:** Runs in `mode: single` (`max_exceeded: silent`) with a trailing `cooldown_minutes` delay so repeated detections on the same camera are throttled without helper entities.

---

## Inputs

- **Required Entities:** `person_sensor` (Reolink `binary_sensor`), `camera`, `snapshot_camera` (optional), `camera_name` (optional), `notify_label` (optional `label`), `notify_device` (optional `mobile_app` devices).
- **Alert Gating:** `alert_always` (`false`), `alarm_panel` (optional), `armed_states` (`armed_away`, `armed_home`), `alert_at_night` (`true`), `alert_time_start` / `alert_time_end` (optional daily window).
- **Cooldown:** `cooldown_minutes` (default `2`, `0–30`).

---

## Related Docs

- `docs/blueprints/camera_person_alert.md`
