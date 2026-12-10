# CHANGELOG — Auto Lock Door When Closed

## v0.1.1 — 2026-12-10 — Minimum Home Assistant 2026.12.1 (#56)

- Minimum Home Assistant version raised to 2026.12.1 (`min_version`). No behaviour change.

## v0.1.0

0.1.0 promoted from legacy, no behaviour change.

- Promoted `lock_management_new.yaml` from legacy into the active `blueprints/automation/lock_management_new/v1/` structure with updated `source_url`, `author: asucrews`, and `Version: 0.1.0` description line.
- Locks `door_lock` and cancels `lock_timer` if `door_sensor` is closed (`off`) 5 seconds after `door_lock` becomes `unlocked`, or starts `lock_timer` if `door_sensor` is open (`on`) and re-checks on `timer.finished`.
