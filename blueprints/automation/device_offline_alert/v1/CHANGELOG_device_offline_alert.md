# CHANGELOG — Device Offline Alert

## v1.0.2 — 2026-12-10 — Minimum Home Assistant 2026.12.1 (#56)

- Minimum Home Assistant version raised to 2026.12.1 (`min_version`). No behaviour change.

## v1.0.1

- **Docs & standards (#17):** Added the `KNOWN LIMITS` section to the blueprint `description` (matching the README's Notes & Limits section). No behaviour change.

## v1.0.0

Initial release.

- Generalized offline/online device alerting automation (`mode: restart`) supporting two offline detection rules: `no_valid_value` (`not has_value()`) and `state_is_not` (`not is_state(entity, online_state)`).
- Triggers on sustained offline state (`for: offline_duration`) to send a tagged notification via a configurable `notify_action`, and on the complementary online transition to send `clear_notification` with the same `notification_tag`.
- Requires `notification_tag` (no default) and documents that the tag must be unique per instance, because a shared tag lets one device's recovery clear another device's alert.
- Adds restart- and reload-safe `init` triggers (`homeassistant` `start` and `automation_reloaded`) because Home Assistant `for:` timers do not survive restarts or automation reloads: if the entity is offline at init, waits up to `offline_duration` for recovery (`wait_template`) and sends the alert on timeout (re-alerting after `offline_duration` if reloaded while still offline, matching the original hand-written automations) or `clear_notification` on recovery, superseded cleanly by `mode: restart` if a live trigger fires; if the entity is already online at init, sends `clear_notification` for `notification_tag` to clear any stale alert from downtime.
- Exposes `entity_id`, live `state`, and `minutes` variables to `notification_message` (and `notification_title`) templates.
