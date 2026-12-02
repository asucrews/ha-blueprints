# CHANGELOG — Device Offline Alert

## v1.0.0

Initial release.

- Generalized offline/online device alerting automation (`mode: restart`) supporting two offline detection rules: `no_valid_value` (`not has_value()`) and `state_is_not` (`not is_state(entity, online_state)`).
- Triggers on sustained offline state (`for: offline_duration`) to send a tagged notification via a configurable `notify_action`, and on the complementary online transition to send `clear_notification` with the same `notification_tag`.
- Adds restart- and reload-safe `init` triggers (`homeassistant` `start` and `automation_reloaded`) because Home Assistant `for:` timers do not survive restarts or automation reloads: if the entity is already offline at init, waits up to `offline_duration` for recovery (`wait_template`) and sends the alert on timeout or `clear_notification` on recovery, superseded cleanly by `mode: restart` if a live trigger fires.
- Exposes `entity_id`, live `state`, and `minutes` variables to `notification_message` (and `notification_title`) templates.
