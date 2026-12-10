# CHANGELOG — Camera Person Alert

## v1.3.2 — 2026-12-10 — Minimum Home Assistant 2026.12.1 (#56)

- Minimum Home Assistant version raised to 2026.12.1 (`min_version`). No behaviour change.

## v1.3.1

Use the full camera entity ID in the notification tag and skip recipients with ambiguous Companion device-name slugs.

- Changed notification `tag` from `person-<camera_object_id>` to `camera-person-<camera_entity>` (using the full camera entity ID) so cameras in different domains or integrations with the same object ID do not replace each other's alerts. The snapshot file path (`/media/camera_alerts/<camera_object_id>.jpg`) is unchanged.
- Added `ambiguous_notify_slugs` detection across all `mobile_app` devices (`integration_entities('mobile_app') | map('device_id') | reject('none') | unique`) before the send loop and a per-recipient guard inside the loop: any recipient whose `mobile_app` device name is missing/empty or whose `slugify` slug is shared by more than one `mobile_app` device is skipped, while other recipients continue to receive the alert.
- Documented that Companion device names must be unique after `slugify`, along with rename instructions (**Settings > Companion app > device name**, then restart the app), in the blueprint description, `notify_label` and `notify_device` input descriptions, README, and docs page.
- **Upgrade note:** After updating to `1.3.1`, the first alert per camera uses the new `camera-person-<camera_entity>` tag, so it will not replace an alert that was already showing with the previous `person-<camera_object_id>` tag. This happens once per camera.

## v1.3.0

- Added `notify_label`, `camera_name`, `snapshot_camera`, iOS live-view/time-sensitive payload keys (`url`, `entity_id`, `push.interruption-level`), and early stop when no recipients resolve (only use devices that receive Companion app notifications; a device without push support stops the remaining sends for that alert).

## v1.2.0

- Added `alert_always` and daily `alert_time_start`/`alert_time_end` gating options.

## v1.1.0

- Limited `person_sensor` picker to Reolink (`integration: reolink`); allowed multiple phones in `notify_device`.

## v1.0.0

Initial release.

- Added automation blueprint sending a Companion app notification with a rolling `/media` camera snapshot when a person binary sensor transitions from `off` to `on`, gated by optional alarm control panel armed states and/or nighttime (`sun.sun` `below_horizon`), with per-camera cooldown via `mode: single`.
