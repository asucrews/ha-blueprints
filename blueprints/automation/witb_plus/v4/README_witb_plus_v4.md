# WITB (Wasp-in-the-Box) Occupancy v4

This folder contains the WITB occupancy blueprint and the templated package generator used to create per-room helpers.

## Files

- `witb_plus.yaml`: occupancy blueprint (automation domain).
- `witb_plus_package_template.yaml`: template used by the generator.
- `packages/`: not in the repo; generated room package files go wherever you point `--out` (`packages/` is git-ignored).
- Generator: `blueprints/generate_witb_packages_templated.py` (run from repo root).

## What the Blueprint Does

WITB infers occupancy for one room using:
- one seal door (privacy/main door behavior),
- one or more transition doors,
- PIR motion,
- optional mmWave support.

Core behavior:
- event-driven occupancy inference (no polling loop),
- optional entry window gating,
- optional failsafe timer behavior,
- optional per-room control helpers (`automation_override`, `force_occupied`, `manual_occupied`),
- `allow_idle_when_sealed` — activity rooms (garage, laundry) can idle out on motion
  timeout even when the seal door is closed; presence rooms (bedroom, bathroom, closet)
  leave this `false` to protect still or sleeping occupants.

Create automations from this blueprint in the Home Assistant UI.

## Optional Door-Entry Occupancy

By default, WITB+ only asserts occupancy when PIR motion (or optionally mmWave) triggers. For spaces where opening a door should turn lights on immediately before the motion sensor sees anyone, enable the opt-in **Door-entry occupancy** option (disabled by default):

- **What it does:** When enabled and configured with a pending helper, a transition or seal door transitioning to open (a closed-to-open edge, not attribute-only updates while already open) while the room is vacant (or already pending) executes in order: turns the pending helper `on`, starts `exit_eval_timer` with `door_entry_timeout_seconds`, turns occupancy `on`, and starts the failsafe timer (if enabled), without stamping `last_motion`.
- **Inputs:**
  - `door_open_asserts_occupancy` (boolean, default `false`) — master toggle for the feature.
  - `door_entry_pending_helper` (`input_boolean`, default `""`) — dedicated helper entity; the feature stays inactive unless both the toggle is `true` and this helper is set.
  - `door_entry_timeout_seconds` (5–600 s, default `60`) — how long door-only occupancy persists if no motion or presence follows.
  - `manual_on_lights` (light entities, multiple, default `[]`) — optional lights (e.g. `light.example_room`) that assert pending occupancy when turned `off` → `on` without a `parent_id` (manual switch or dashboard) while vacant, starting `exit_eval_timer` for `exit_timeout_seconds` (without stamping `last_motion`). Requires `door_open_asserts_occupancy: true` and `door_entry_pending_helper` set; otherwise has no effect, and when empty no trigger is attached. Has no effect when already occupied. Motion or mmWave confirms it; otherwise block 5a2 clears when the timer finishes. Because it requires `parent_id` to be `none`, a light switched through another Home Assistant automation or script does not count as a hand-on.
- **Pending helper:** Uses an explicit `input_boolean.<slug>_door_entry_pending` helper (directly visible and testable) to record that occupancy was asserted solely by a door opening or manual light turn-on.
- **Generating the helper:** Set `door_entry: true` on a room in `rooms.yaml` (or pass `--door-entry` to `generate_witb_packages_templated.py`) to include the opt-in `door_entry` helper block.
- **Reconciliation & Home Assistant startup:**
  - A **reconcile** block sits immediately after block 3 (`manual_occupied`) and before block 4 (`motion_on`), gated on `door_entry_enabled`. On every trigger, it checks live state to self-heal after `mode: restart` kills or Home Assistant restarts: if pending is `on` and `exit_eval_timer` is `idle`, it restarts `exit_eval_timer` with `door_entry_timeout_seconds` when occupancy is `on` (except the timer's own finish), or turns pending `off` when occupancy is `off`.
  - A `homeassistant` `start` trigger (`ha_start_door_entry`) is attached **only when** `door_open_asserts_occupancy` is `true` (via `trigger_variables` and `enabled:`), so startup triggers reconciliation when enabled and does nothing when disabled. `force_occupied` (block 2) and `manual_occupied` (block 3) re-assert on the start trigger just as they do on any trigger.
- **Interaction with motion, exit, and controls:**
  - If PIR motion (`motion_on`) or mmWave presence (`mmwave_on`) arrives while pending is `on`, the pending helper is cleared, `exit_eval_timer` is cancelled, and occupancy continues under normal WITB+ rules.
  - If a second door opens while pending is `on`, the normal `exit_timeout_seconds` start (block 5) is skipped and the short `door_entry_timeout_seconds` timer restarts instead.
  - If `exit_eval_timer` finishes while pending is still `on`, motion is `off`, mmWave is clear, and no `force_occupied`/`manual_occupied` helper is `on`, occupancy and the pending helper clear automatically (even if the seal door closed). If a run reaches block 5a2 and the clear conditions do not hold (for example, motion is still `on`, a `manual_occupied` helper is `on`, or mmWave is blocking), a fallback branch clears only the pending helper, promoting the room to normal occupancy so pending cannot stay stale and suppress block 5. All other occupancy-clear paths also clear the pending helper so it cannot become stale.
  - **Force & override:** Block 2 (`force_occupied` `on`) cancels `exit_eval_timer` and stops the run before reconcile, and `automation_override` halts all runs; pending is reconciled on the next trigger after they end.

## Package Helpers

Generated package files define helpers/templates only (not automations). Load them with:

```yaml
homeassistant:
  packages: !include_dir_merge_named packages/
```

Typical entities include:
- `input_boolean.<slug>_occupied`
- `input_boolean.<slug>_door_entry_pending` (optional)
- `input_datetime.<slug>_last_motion`
- `input_datetime.<slug>_last_door`
- `input_datetime.<slug>_last_exit_door` (optional)
- `timer.<slug>_exit_eval` (required by the blueprint)
- `timer.<slug>_failsafe` (optional)
- `binary_sensor.<slug>_occupied_effective` (template sensor)

## Generator Usage

Run from repo root:

```bash
python3 blueprints/generate_witb_packages_templated.py \
  --rooms "Office" "Master Bathroom Toilet" \
  --template blueprints/automation/witb_plus/v4/witb_plus_package_template.yaml \
  --out packages/witb
```
