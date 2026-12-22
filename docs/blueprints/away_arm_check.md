# Leave and arm with checks

Implementation documentation for `away_arm_check.yaml` (`v1.0.0`).

## Source

- Blueprint: `blueprints/script/away_arm_check/v1/away_arm_check.yaml`
- Family README: `blueprints/script/away_arm_check/README.md`
- Version README: `blueprints/script/away_arm_check/v1/README_away_arm_check_v1.md`
- Changelog: `blueprints/script/away_arm_check/v1/CHANGELOG_away_arm_check.md`
- Example: `examples/away_arm_check/leave_home_scripts.yaml`
- Runtime test: `tests/away_arm_check_runtime.py`

## Scope

Orchestrates a safe leave/arm sequence: run pre-arm scripts in order, secure locks and covers, wait for confirmation, and arm only when everything confirms secured.

- **Does:** Run `pre_scripts` sequentially and await each; call `lock.lock` and `cover.close_cover` (`continue_on_error: true`); wait up to `check_timeout` for all locks `locked` and all covers `closed`; arm `alarm_panel` in `away`/`home`/`night` mode if all checks pass; otherwise send a persistent notification and optional `notify.send_message` listing every unsecured entity without arming.
- **Does not:** Retry failed locks/covers or arm in a bypass/force mode when checks fail.

## Min HA Version

`2026.12.1` (uses `action:` syntax, `repeat.for_each` with templated `action`, `notify.send_message`, and collapsible input sections).

## Inputs

### Alarm & Securing

| Input | Type | Default | Purpose |
|---|---|---|---|
| `alarm_panel` | `entity` (`alarm_control_panel`) | required | Alarm control panel to arm |
| `arm_mode` | `select` (`away`/`home`/`night`) | `away` | Arming service to call when secured |
| `locks` | `entity` (`lock`, multiple) | `[]` | Locks to lock and verify `locked` |
| `covers` | `entity` (`cover`, multiple) | `[]` | Covers to close and verify `closed` |
| `check_timeout` | `duration` | `00:01:00` | Max wait for locks and covers to finish securing |

### Pre-arm scripts (optional)

| Input | Type | Default | Purpose |
|---|---|---|---|
| `pre_scripts` | `entity` (`script`, multiple) | `[]` | Scripts run in order and awaited before locking/closing |

### Failure notifications (optional)

| Input | Type | Default | Purpose |
|---|---|---|---|
| `display_names` | `object` | `{}` | Optional `entity_id` → label overrides for failure text (fallback: `friendly_name` or `entity_id`) |
| `notify_entity` | `entity` (`notify`) | `""` | Optional `notify` entity alerted alongside persistent notification |
| `notification_title` | `text` | `Leave and arm - alarm NOT armed` | Alert title |
| `persistent_notification_id` | `text` | `away_arm_check_failed` | Persistent notification ID (empty omits ID) |

## Behavior

- **Mode:** `single` (`max_exceeded: silent`) so duplicate invocations while waiting are ignored.
- **Pre-scripts:** `repeat.for_each` invokes each script via `action: "{{ repeat.item }}"`, which awaits each script in order before moving on.
- **Securing & Wait:** Commands `lock.lock` and `cover.close_cover` (`continue_on_error: true`) for non-empty lists, then waits (`wait_template`, `continue_on_timeout: true`) up to `check_timeout` for every lock to be `locked` and every cover to be `closed`.
- **Success path:** All locks `locked` and all covers `closed` → calls `alarm_control_panel.alarm_arm_<arm_mode>` on `alarm_panel`.
- **Failure path:** Any lock not `locked` or cover not `closed` (including `unavailable`/`unknown`) → builds `<label> is not locked` / `<label> is not closed` joined with `"; "` followed by `". The alarm was not armed."`, creates a persistent notification, and optionally calls `notify.send_message` (`continue_on_error: true`).

## Setup Order

1. Install `blueprints/script/away_arm_check/v1/away_arm_check.yaml` into Home Assistant (`blueprints/script/<namespace>/away_arm_check.yaml`).
2. Create a script instance from `Leave and arm with checks (1.0.0)` and bind `alarm_panel`, `locks`, `covers`, and optional `pre_scripts`.
3. Optionally configure `display_names`, `notify_entity`, `notification_title`, and `persistent_notification_id`.
