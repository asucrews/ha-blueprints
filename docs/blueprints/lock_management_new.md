# Auto Lock Door When Closed

Implementation documentation for `lock_management_new.yaml` (`v0.1.1`).

## Source

- Blueprint: `blueprints/automation/lock_management_new/v1/lock_management_new.yaml`
- Blueprint README: `blueprints/automation/lock_management_new/v1/README_lock_management_new_v1.md`
- Changelog: `blueprints/automation/lock_management_new/v1/CHANGELOG_lock_management_new.md`
- Example: `examples/lock_management_new/side_door_automation.yaml`

## Scope

Automatically re-locks a smart door lock after unlocking while preventing the bolt from extending into an open doorframe by waiting on a `timer` helper whenever the door contact sensor is open.

- **Does:** Lock the door 5 seconds after unlocking if the door sensor is closed (`off`), start a `timer` helper if the door is open (`on`), and re-check on `timer.finished` until the door is closed (canceling the timer once locked).
- **Does not:** Detect door-close transitions immediately (re-checking occurs when `lock_timer` finishes), manage PIN codes, or send lock/jam notifications.

## Min HA Version

`2026.12.1`

## Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `door_lock` | `entity` (`lock`) | required | Smart lock entity to monitor and lock |
| `door_sensor` | `entity` (`binary_sensor`, `door`) | required | Door contact sensor (`on` = open, `off` = closed) |
| `lock_timer` | `entity` (`timer`) | required | Timer helper controlling open-door re-check intervals |

## Behavior

- **Mode:** `single`.
- **Triggers:**
  - `Unlocked`: `door_lock` state `to: unlocked` for `5` seconds.
  - `Locked`: `door_lock` state `to: locked` for `5` seconds (matched by no branch in `choose`; completes with no action).
  - `Door timer is done`: `timer.finished` event with `event_data.entity_id: !input lock_timer`.
- **Actions:**
  1. On `Unlocked`:
     - If `door_sensor` is `on` (open): call `timer.start` on `lock_timer`.
     - If `door_sensor` is `off` (closed): call `lock.lock` on `door_lock` and `timer.cancel` on `lock_timer`.
  2. On `Door timer is done`:
     - If `door_sensor` is `off` (closed): call `lock.lock` on `door_lock` and `timer.cancel` on `lock_timer`.
     - If `door_sensor` is `on` (open): call `timer.start` on `lock_timer` to wait another interval.

## Setup Order

1. Create a `timer` helper in Home Assistant (for example `timer.side_door_auto_lock` with duration `00:05:00`).
2. Install `blueprints/automation/lock_management_new/v1/lock_management_new.yaml`.
3. Create an automation from `Auto Lock Door When Closed (0.1.1)` and bind `door_lock`, `door_sensor`, and `lock_timer`.
