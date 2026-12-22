# CHANGELOG — Halo Display Sync

## v1.0.0

Initial release.

- Daily desired-state reconciliation for a paired LED ring light (`ring_light`) and display backlight (`screen_light`): off during `off_start`–`off_end` (supports midnight crossing `start > end`; `start == end` disables the off window), dim levels during the dim period (`dim_enabled` ON with optional `dim_entity` or `sun.sun` `below_horizon`), and day levels otherwise. Outside the off window with `dim_enabled` ON, an unavailable/unknown dim source stops cleanly as a no-op and holds current levels until the source recovers.
- Writes only lights that are off target (on/off state, or brightness outside `tolerance_pct`), sending `light.turn_on` with `brightness_pct` only (or `light.turn_off` for off) so ring colour and effect remain untouched.
- Triggers on `off_start`, `off_end`, `dim_change` (including recovery from `unavailable`/`unknown`), `ha_start` (`homeassistant` `start` and `automation_reloaded`), `device_back` (optional `online_entity` to `on` or either light from `unavailable`/`unknown`), `manual_change` (state or `brightness` attribute held for `manual_grace`, ignoring `rgb_color` and `unavailable`/`unknown`), `override_off`, `blocker_released`, and manual runs.
- Loop avoidance (`mode: restart`): `manual_change` passes the top-level condition only when the triggering light is still off target.
- Boot/connect settle (`boot_settle`, default `20 s`): waits using `last_changed` of `online_entity` (or both lights when omitted) so restarted runs do not extend the settle wait; unavailable/unknown/offline entities stop cleanly as a no-op.
- Optional `night_mode_select`: keeps the device firmware night mode select at `Off` (skipped if unavailable or lacking an `Off` option).
- Verify and retry (`5 s` initial settle, up to `4` sends `60 s` apart, comparing pre-write power state and brightness so colour/effect updates do not cancel retries, dropping entries if the dim source becomes unavailable outside the off window, and logging one `system_log.write` warning on logger `blueprints.halo_display_sync` if anything remains off target; half-taken writes defer to the next `manual_change`).
- Controls: `automation_override`, `blocking_entities`, and `extra_conditions`.
