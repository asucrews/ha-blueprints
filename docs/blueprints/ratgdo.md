# Ratgdo 2.5i

Implementation documentation for both `v2` Ratgdo 2.5i blueprints:
- **`ratgdo_25i.yaml`** (`v2.2.2`) — current version.
- **`ratgdo_2.5i.yaml`** (`v2.1.3`) — older version, same behaviour.

## Scope

Single-responsibility garage door mechanics automation for Ratgdo 2.5i devices.

- **Does:** Start an optional auto-close timer when the door opens, cancel the timer on close, auto-close on `timer.finished` when no obstruction is active and bypass is off, restart the timer on obstruction or bypass, cancel auto-close for the current session when the physical wall button is pressed while open, and send optional tagged notifications.
- **Does not:** Control garage lights or manage room occupancy (pair with WITB+ through an `input_boolean` that mirrors the door state and is bound to WITB+ `manual_occupied`, which accepts `input_boolean` only).
- **Documented differences (`v2.2.1` vs `v2.1.2`):** `ratgdo_25i.yaml` (`v2.2.1`) updates `trigger:`/`action:` to plural `triggers:`/`actions:`, renames the `optional_entities` input section to `optional_settings` with section `icon` fields (`mdi:garage`, `mdi:tune`), removes a redundant `timer.cancel` before `timer.start` in the `timer_done` obstruction branch (the timer is already `idle` when `timer.finished` fires), and updates the filename, `source_url`, `name`, and changelog reference (`CHANGELOG_ratgdo_25i.md` vs `CHANGELOG_ratgdo.md`).

## Source

- Newer blueprint (`v2.2.2`): `blueprints/automation/ratgdo/v2/ratgdo_25i.yaml`
  - README: `blueprints/automation/ratgdo/v2/README_ratgdo_25i_v2.md`
  - Changelog: `blueprints/automation/ratgdo/v2/CHANGELOG_ratgdo_25i.md`
  - Rules: `blueprints/automation/ratgdo/v2/rules_ratgdo_25i.md`
  - Use cases: `blueprints/automation/ratgdo/v2/use_cases_ratgdo_25i.md`
- Older blueprint (`v2.1.3`): `blueprints/automation/ratgdo/v2/ratgdo_2.5i.yaml`
  - README: `blueprints/automation/ratgdo/v2/README_ratgdo_v2.md`
  - Changelog: `blueprints/automation/ratgdo/v2/CHANGELOG_ratgdo.md`

## Min HA Version

`2026.12.1` (both files)

## Inputs

Both `ratgdo_25i.yaml` and `ratgdo_2.5i.yaml` expose the same six inputs (the optional section is named `optional_settings` in `ratgdo_25i.yaml` and `optional_entities` in `ratgdo_2.5i.yaml`):

| Section | Input | Type | Default | Purpose |
|---|---|---|---|---|
| `required_entities` | `ratgdo_device` | `entity` (`cover`) | required | Ratgdo garage door cover entity |
| `required_entities` | `obstruction_entity` | `entity` (`binary_sensor`) | required | Obstruction binary sensor (`on` = obstructed) |
| `optional_settings` / `optional_entities` | `garage_door_timer_helper` | `entity` (`timer`) | `[]` | Auto-close countdown timer; empty disables auto-close |
| `optional_settings` / `optional_entities` | `bypass_helper` | `entity` (`input_boolean`) | `[]` | When `on`, skips auto-close and restarts the timer |
| `optional_settings` / `optional_entities` | `button_entity` | `entity` (`binary_sensor`) | `[]` | Physical wall button; cancels auto-close for current session while open |
| `optional_settings` / `optional_entities` | `notify_group` | `text` | `""` | Notification service name without `notify.` prefix (e.g. `notify_example`) |

## Behavior

- **Mode:** `single` (`max_exceeded: silent`).
- **Triggers:**
  - `door_opened`: `ratgdo_device` `opening` → `open` — starts `garage_door_timer_helper` (if set) and sends notification (`tag-ratgdo`).
  - `door_closed`: `ratgdo_device` `closing` → `closed` — cancels `garage_door_timer_helper` (if set) and sends notification (`tag-ratgdo`).
  - `timer_done`: `timer.finished` for `garage_door_timer_helper`, only while `ratgdo_device` is `open` or `opening` — checks `bypass_helper` first (restarts timer + notifies `tag-ratgdo-bypass`), then `obstruction_entity` (restarts timer + notifies `tag-ratgdo-obstruction`), otherwise closes `ratgdo_device`.
  - `obstruction_found`: `obstruction_entity` `off` → `on` while open and `garage_door_timer_helper` is set — cancels and restarts timer, notifies (`tag-ratgdo-obstruction`).
  - `button_pressed`: `button_entity` `off` → `on` while open — cancels timer for this session only, notifies (`tag-ratgdo-button`).

## Setup Order

1. Create optional helpers in Home Assistant (`timer.example_garage_door_auto_close` and `input_boolean.example_garage_door_bypass`).
2. Install either `blueprints/automation/ratgdo/v2/ratgdo_25i.yaml` (`Ratgdo 2.5i (2.2.2)`) or `blueprints/automation/ratgdo/v2/ratgdo_2.5i.yaml` (`Ratgdo 2.5i (2.1.3)`).
3. Create an automation from the installed blueprint (`Ratgdo 2.5i (2.2.2)` or `Ratgdo 2.5i (2.1.3)`) and bind `ratgdo_device`, `obstruction_entity`, and any optional timer, bypass, wall button, or notification service.
