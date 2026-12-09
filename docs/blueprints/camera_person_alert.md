# Camera Person Alert

Implementation documentation for `camera_person_alert.yaml` (`v1.3.0`).

## Scope

Sends a high-priority Home Assistant Companion app notification with a rolling camera snapshot when a Reolink person detection sensor transitions from `off` to `on`.

- **Does:** Gate alerts with OR logic across always-on mode, armed alarm states, nighttime (`sun.sun` `below_horizon`), and a local daily time window (supports midnight wrap); resolve recipients from `notify_label` (`mobile_app` devices only) plus `notify_device` with deduplication; capture a rolling snapshot to `/media/camera_alerts/<camera_object_id>.jpg`; send Android/iOS deep-link and time-sensitive metadata; throttle repeated alerts via a trailing cooldown.
- **Does not:** Require external cooldown helper entities, or fail notifications if `camera.snapshot` fails (`continue_on_error: true`).

## Source

- Blueprint: `blueprints/automation/camera_person_alert/v1/camera_person_alert.yaml`
- Blueprint README: `blueprints/automation/camera_person_alert/v1/README_camera_person_alert_v1.md`

## Min HA Version

`2024.10.0`

## Inputs

| Section | Input | Type | Default | Purpose |
|---|---|---|---|---|
| `required_entities` | `person_sensor` | `entity` (`reolink` `binary_sensor`) | required | Person detection sensor triggering on `off` → `on` |
| `required_entities` | `camera` | `entity` (`camera`) | required | Camera opened on tap, and fallback for snapshots/naming |
| `required_entities` | `snapshot_camera` | `entity` (`camera`) | `""` | Optional higher-resolution camera entity for snapshots |
| `required_entities` | `camera_name` | `text` | `""` | Optional short camera name for title/message |
| `required_entities` | `notify_label` | `label` | `""` | Optional label whose `mobile_app` devices receive alerts |
| `required_entities` | `notify_device` | `device` (`mobile_app`, multiple) | `[]` | Optional Companion app devices to notify |
| `gating_settings` | `alert_always` | `boolean` | `false` | Alert on every detection regardless of other gates |
| `gating_settings` | `alarm_panel` | `entity` (`alarm_control_panel`) | `""` | Optional alarm panel checked against `armed_states` |
| `gating_settings` | `armed_states` | `select` (multiple) | `['armed_away', 'armed_home']` | Alarm states allowing alerts when `alarm_panel` is set |
| `gating_settings` | `alert_at_night` | `boolean` | `true` | Alert whenever `sun.sun` is `below_horizon` |
| `gating_settings` | `alert_time_start` | `time` | `""` | Optional daily window start (inclusive) |
| `gating_settings` | `alert_time_end` | `time` | `""` | Optional daily window end (exclusive) |
| `cooldown_settings` | `cooldown_minutes` | `number` (`0–30`, min) | `2` | Trailing cooldown delay before the next alert can run |

## Behavior

- **Mode:** `single` (`max_exceeded: silent`).
- **Triggers:** `state` trigger on `person_sensor` (`from: "off"`, `to: "on"`).
- **Conditions:** Passes if `alert_always` is `true`, OR `alarm_panel` state is valid and in `armed_states`, OR `alert_at_night` is `true` and `sun.sun` is `below_horizon`, OR `alert_time_start` and `alert_time_end` are both set, differ, and bound the current local time.
- **Actions:**
  1. Resolves deduplicated `mobile_app` recipient devices from `notify_label` and `notify_device`; stops early if empty.
  2. Captures a snapshot via `camera.snapshot` (`continue_on_error: true`) to `/media/camera_alerts/<camera_object_id>.jpg`.
  3. Sends `notify.mobile_app_<slug>` (`continue_on_error: true`) with cache-busted `/media/local/camera_alerts/<camera_object_id>.jpg?ts=<ts>`, `clickAction`, iOS `url`/`entity_id`/`interruption-level: time-sensitive`, and `tag: person-<camera_object_id>`.
  4. Waits `cooldown_minutes` before finishing so `mode: single` throttles subsequent detections.

## Setup Order

1. Ensure `/media` is configured in Home Assistant's `allowlist_external_dirs` for snapshot writes.
2. Install `blueprints/automation/camera_person_alert/v1/camera_person_alert.yaml`.
3. Create an automation from `Camera Person Alert (1.3.0)` and bind `person_sensor`, `camera` (e.g. `camera.example_entry`), and recipient devices/label.
4. Configure gating (`alert_always`, `alarm_panel`, `alert_at_night`, or time window) and `cooldown_minutes`.
