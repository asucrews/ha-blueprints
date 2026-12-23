# WITB+ Occupancy (v4)

## Scope

- Source blueprint: `blueprints/automation/witb_plus/v4/witb_plus.yaml`
- Blueprint name: `WITB+ (4.6.3)`
- Home Assistant minimum: `2026.12.1`
- Domain: `automation`

This blueprint infers occupancy for one room using door semantics plus motion:
- One seal door (`main/privacy` semantics)
- One or more transition doors (`entry/exit` semantics)
- PIR motion, with optional mmWave support

Door inputs accept a `binary_sensor` with device class `door` (`on` = open) or an enum `sensor` (`Open`/`Tilted` = open, `Closed` = closed).

## Behavior Model

1. Motion asserts occupancy.
2. Occupancy clears only when exit is possible.
3. Closed seal door blocks normal clear behavior (unless `allow_idle_when_sealed` is on).
4. Optional failsafe timer can clear only when exit conditions are valid; it restarts while the seal door is closed. A hard deadlock break clears the room when motion has been off for 1.5 times the failsafe duration, no `force_occupied` / `manual_occupied` helper is on, and the presence sensor is not on (when `mmwave_blocks_clear` is on; an unavailable sensor still lets it clear).
5. Optional control booleans gate behavior:
   - `automation_override` ON: automation is hands-off.
   - `force_occupied` ON: pins occupancy ON.
   - `manual_occupied` ON: asserts ON and holds occupancy; normal clear rules resume once every manual helper is off.

## Required Helpers

Per room, create and bind:
- `input_boolean.<slug>_occupied`
- `input_datetime.<slug>_last_motion`
- `input_datetime.<slug>_last_door`
- `timer.<slug>_exit_eval`

Optional but supported:
- `input_datetime.<slug>_last_exit_door`
- `input_boolean.<slug>_latched`
- `input_boolean.<slug>_automation_override`
- `input_boolean.<slug>_force_occupied`
- `input_boolean.<slug>_manual_occupied`
- `timer.<slug>_failsafe`
- `input_number.<slug>_failsafe_timeout` (`failsafe_timeout_helper`)
- `input_number.<slug>_entry_window_seconds` (`entry_window_helper`)
- `input_boolean.<slug>_door_entry_pending` (opt-in `door_entry` block; `door_entry_pending_helper`)

Use generator (from the repo root):

```bash
python3 blueprints/generate_witb_packages_templated.py \
  --rooms "Office" "Master Bathroom Toilet" \
  --template blueprints/automation/witb_plus/v4/witb_plus_package_template.yaml \
  --out packages/witb
```

## Input Reference

### Sensors

- `seal_door` (required): main/privacy door (`binary_sensor` door, or enum `sensor`).
- `transition_doors` (required): one or more entry/exit doors (`binary_sensor` door or enum `sensor`, multiple). Include the seal door if it is also a transition door.
- `motion_sensor` (required): PIR motion (`binary_sensor` motion).

### Optional mmWave

- `mmwave_sensor` (default: empty): optional presence sensor.
- `mmwave_blocks_clear` (default: `true`): if ON, mmWave ON blocks occupancy clearing.
- `mmwave_asserts_occupied` (default: `false`): if ON, mmWave may assert occupancy ON.

### Occupancy Helpers

- `occupancy_helper` (required): target occupancy `input_boolean`.
- `last_motion_helper` (required): `input_datetime` storing last motion ON.
- `last_door_helper` (required): `input_datetime` storing last door state change.
- `exit_eval_timer` (required): `timer` that drives the non-blocking door-open exit evaluation. Its duration is `exit_timeout_seconds`.
- `last_exit_door_helper` (default: empty): optional timestamp of a door opening while occupied, for "door closes behind you" rooms.
- `exit_recent_window_seconds` (default: `180`): recency window used with `last_exit_door_helper`.
- `exit_mark_requires_recent_motion` (default: `true`): only record `last_exit_door_helper` when motion is on or was seen within `exit_mark_motion_window_seconds`.
- `exit_mark_motion_window_seconds` (default: `45`): how recent motion must be for that exit mark.
- `latched_helper` (default: empty): optional debug latch helper (on while the seal door is closed and the room is occupied).
- `exit_timeout_seconds` (default: `60`): no-motion exit delay before clearing.
- `allow_idle_when_sealed` (default: `false`): let activity rooms (garage, laundry) clear on motion timeout even while the seal door is closed.

### Per-Room Controls

- `automation_override` (default: empty): if ON, automation does nothing.
- `force_occupied` (default: empty, multiple): if any is ON, keeps occupancy ON and blocks all clearing.
- `manual_occupied` (default: empty, multiple): if any is ON, asserts occupancy and blocks the exit timer, PIR timeout, mmWave timeout and failsafe clears; normal clearing resumes once all are off.

### Entry Gating

- `require_door_for_entry` (default: `false`): require recent door activity for motion-based entry.
- `entry_window_seconds` (default: `15`): recent-door window used by entry gating. Fallback for `entry_window_helper`: the helper wins only when set and numeric (4.4.1).

### Failsafe

- `enable_failsafe` (default: `true`): enable safe timer-based stuck-state recovery.
- `failsafe_timer` (default: empty): timer entity used when failsafe enabled.
- `failsafe_minutes` (default: `180`): failsafe duration loaded on occupancy assert/refresh. Fallback for `failsafe_timeout_helper`: the helper wins only when set and numeric (4.4.1).
- `failsafe_timeout_helper` (default: empty): optional `input_number` that overrides `failsafe_minutes` when set and numeric.
- `entry_window_helper` (default: empty): optional `input_number` that overrides `entry_window_seconds` when set and numeric.

### Door-entry occupancy (opt-in)

- `door_open_asserts_occupancy` (default: `false`): opening a transition or seal door asserts occupancy while vacant.
- `door_entry_pending_helper` (default: empty): `input_boolean` marking door-only occupancy; the feature stays off unless it is set.
- `door_entry_timeout_seconds` (default: `60`): how long door-only occupancy lasts if no motion or presence follows.
- `manual_on_lights` (default: empty, multiple lights): lights turned off to on by a person while vacant assert pending occupancy.

See the version README for details.

## Trigger/Action Summary

- Motion ON updates occupancy and timestamps.
- Door changes refresh door timestamps.
- Door-open and motion-off-for windows perform clear checks (the `exit_eval_timer` runs for `exit_timeout_seconds`).
- Optional mmWave off-for window participates in clear checks.
- Timer finished event handles safe failsafe clear logic.

## Recommended Setup Order

1. Generate/load room helpers and template sensors.
2. Create automation from this blueprint in Home Assistant UI.
3. Bind door/motion entities and helpers.
4. Validate behavior with short `exit_timeout_seconds` first, then tune upward.
