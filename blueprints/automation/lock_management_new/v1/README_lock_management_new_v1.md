# Auto Lock Door When Closed v1

Timer-backed auto-lock automation blueprint (`v0.1.0`). Locks a door automatically 5 seconds after unlocking if the door is closed, or defers locking via a `timer` helper while the door remains open.

## Files

- `lock_management_new.yaml` — automation blueprint (`v0.1.0`).
- `CHANGELOG_lock_management_new.md` — version history.

## What the Blueprint Does

- **Triggers (`mode: single`):**
  1. `Unlocked`: `door_lock` transitions to `unlocked` for `5` seconds.
  2. `Locked`: `door_lock` transitions to `locked` for `5` seconds (no-op branch in `choose`).
  3. `Door timer is done`: `timer.finished` event for `lock_timer`.
- **Actions:**
  - On `Unlocked`:
    - If `door_sensor` is `on` (door open): calls `timer.start` on `lock_timer`.
    - If `door_sensor` is `off` (door closed): calls `lock.lock` on `door_lock` and `timer.cancel` on `lock_timer`.
  - On `Door timer is done`:
    - If `door_sensor` is `off` (door closed): calls `lock.lock` on `door_lock` and `timer.cancel` on `lock_timer`.
    - If `door_sensor` is `on` (door open): calls `timer.start` on `lock_timer` to wait another timer interval until the door closes.

## Helper Prerequisite

Requires one `timer` helper per door (created in Home Assistant UI under **Settings → Devices & services → Helpers** or in YAML) whose configured duration controls how long the blueprint waits before re-checking an open door.

## Key Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `door_lock` | `entity` (`lock`) | required | Smart lock entity to control |
| `door_sensor` | `entity` (`binary_sensor`, `door`) | required | Door contact sensor (`on` = open, `off` = closed) |
| `lock_timer` | `entity` (`timer`) | required | Timer helper used to delay locking while the door is open |

## Setup

1. Create a `timer` helper for the door with your preferred re-check duration (for example `00:05:00`).
2. Create an automation from `Auto Lock Door When Closed (0.1.0)` in the Home Assistant UI (or YAML).
3. Bind `door_lock`, `door_sensor`, and `lock_timer`.
