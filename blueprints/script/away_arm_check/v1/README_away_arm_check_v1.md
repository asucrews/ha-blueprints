# Leave and arm with checks (v1.0.0)

Script blueprint (`domain: script`) that runs optional pre-arm scripts in order, secures configured locks and covers, waits up to `check_timeout`, and arms an `alarm_control_panel` if everything is secured—or notifies without arming if any lock or cover is not secured.

## Files

- [`away_arm_check.yaml`](away_arm_check.yaml) (`v1.0.0`, min HA `2026.12.1`)
- [`CHANGELOG_away_arm_check.md`](CHANGELOG_away_arm_check.md)

## How It Works

1. Runs each script in `pre_scripts` sequentially via `repeat.for_each` and `action: "{{ repeat.item }}"`, awaiting each script before starting the next.
2. Calls `lock.lock` on `locks` (when non-empty) and `cover.close_cover` on `covers` (when non-empty), each with `continue_on_error: true`.
3. Waits up to `check_timeout` (`continue_on_timeout: true`) for every lock to report `'locked'` and every cover to report `'closed'`.
4. Re-evaluates lock and cover states:
   - All secured → calls `alarm_control_panel.alarm_arm_away`, `alarm_arm_home`, or `alarm_arm_night` according to `arm_mode`.
   - Any unsecured (`unlocked`, `open`, `unavailable`, `unknown`, etc.) → formats `<label> is not locked` / `<label> is not closed` joined with `"; "` plus `". The alarm was not armed."` using `display_names` overrides (falling back to `friendly_name` or `entity_id`), creates a persistent notification, and sends `notify.send_message` when `notify_entity` is set (`continue_on_error: true`).

## Standards Notes

- `mode: single` (`max_exceeded: silent`): prevents overlapping leave/arm runs from colliding while waiting for locks or covers.
- Controls & Gating (`automation_override`, `blocking_entities`, `extra_conditions`, `respect_others`) are omitted because this is an explicit user-triggered leaving/arming script rather than an autonomous automation.
