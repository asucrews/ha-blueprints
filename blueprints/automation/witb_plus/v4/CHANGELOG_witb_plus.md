# CHANGELOG — WITB+ (Where Is The Body — Room Occupancy Inference)

All notable changes to this blueprint are documented here.  
Format: `[version] — date — summary`, followed by itemized changes.

---

## [4.6.4] — 2026-12-29 — Remove no-op `max_exceeded` (#144)

- Remove no-op `max_exceeded: silent`; it is ignored with `mode: restart`. No behaviour change.

---

## [4.6.3] — 2026-12-23 — Failsafe respects presence (#121)

- **Failsafe hard deadlock break (block 8 Condition B)** no longer clears while the presence
  sensor is exactly ON (configured and `mmwave_blocks_clear` true); the failsafe timer
  restarts instead, as for a sealed room. Clearing resumes at the next expiry once
  presence is off.
- The new presence guard checks the sensor state directly instead of reusing `mm_clear_ok`,
  so an `unavailable`/`unknown` sensor still lets the deadlock break clear, as before.
  A sensor stuck ON holds the room until it is fixed or `mmwave_blocks_clear` is off.

---

## [4.6.2] — 2026-12-10 — Minimum Home Assistant 2026.12.1 (#56)

- Minimum Home Assistant version raised to 2026.12.1 (`min_version`).
- `manual_occupied` input and CONTROLS help text now say what the logic does: while any helper is ON,
  occupancy is asserted and held (exit, timeout and failsafe clears are blocked); normal clearing
  resumes once all are OFF. Text only, no logic change.
- Package template: the Override Active sensor is named `Room Friendly Name WITB Override Active`
  (the `Name` token was missing). The `unique_id` is unchanged, so existing entities keep their IDs.
- No trigger, condition or action changes.

---

## [4.6.1] — 2026-12-08 — Render native boolean false in optional-input variables (#2)

### Fixed

- **Optional-input variable fallback branches** (`ov_on`, `force_on`, `manual_on`,
  `exit_recent_rt`, `force_on_rt`, `manual_on_rt`): replace bare `false` with `{{ false }}`
  so Home Assistant's variable parser evaluates omitted optional inputs to native boolean
  `False` instead of the truthy string `'false'` (which caused `{{ not ov_on }}`,
  `{{ not force_on }}`, and `{{ not manual_on }}` guards to evaluate `False` when those
  inputs were left empty).

---

## [4.6.0] — 2026-12-07 — Manual-on lights pending entry and failsafe motion check

### Added

- **Optional `manual_on_lights` input** (light entities, multiple, default `[]`) in the
  `door_entry` section:
  - When non-empty, attaches a `manual_light_on` state trigger watching `from: "off"` to
    `to: "on"` (via `trigger_variables` `manual_on_lights_t` and `enabled:`); when empty, no
    trigger is attached.
  - Requires `door_entry_enabled` (`door_open_asserts_occupancy: true` and
    `door_entry_pending_helper` set); otherwise has no effect.
  - Top-level `condition:` gates `manual_light_on` (`door_entry_enabled`,
    `occupancy_helper` `'off'`, `from_state` `'off'`, `to_state` `'on'`, and
    `to_state.context.parent_id is none`; other triggers unaffected) so ignored light
    events cannot interrupt an in-flight `mode: restart` run. Block `5a1` retains the same
    guards as defense-in-depth.
  - **Block `5a1`** (after block `5a` and before `5a2`): when vacant (`occupancy_helper` is
    `off`), `door_entry_enabled` is true, and `trigger.to_state.context.parent_id` is `none`
    (manual switch/dashboard turn-on, excluding automation/script actions and excluding
    `unavailable`/`unknown` restores via `from: "off"`), turns `door_entry_pending_helper`
    on, starts `exit_eval_timer` for `exit_timeout_seconds` (`exit_eval_duration`), turns
    `occupancy_helper` on, and starts `failsafe_timer` if enabled (without stamping
    `last_motion`, matching block `5a`). Motion or mmWave confirms via block `4`/`4b`;
    otherwise block `5a2` clears when `exit_eval_timer` finishes. When already occupied, no
    change.
- Blueprint `description` updated to reference `CHANGELOG_witb_plus.md`.

### Fixed

- **Failsafe hard deadlock break (block 8 Condition B)** now also requires `motion_sensor` to
  be `off` (`is_state(motion, 'off')`). Because `last_motion` is stamped only on motion
  start, continuous motion held active longer than `1.5×` the failsafe duration previously
  cleared occupancy while someone was still moving.

---

## [4.5.0] — 2026-11-29 — Optional door-entry occupancy

### Added

- **Opt-in `door_entry` input section** (collapsed by default, no change when disabled):
  - `door_open_asserts_occupancy` (boolean, default `false`) — allows opening a transition
    or seal door to assert occupancy immediately before motion is detected.
  - `door_entry_pending_helper` (`input_boolean`, default `""`) — dedicated helper tracking
    door-only occupancy until PIR motion or mmWave presence arrives; feature is active only
    when `door_open_asserts_occupancy` is `true` and this helper is set to a non-empty entity ID.
  - `door_entry_timeout_seconds` (number, 5–600 s, default `60`) — timeout for door-asserted
    occupancy when no motion or presence follows.
- **Top-level `trigger_variables` and startup trigger (`ha_start_door_entry`)**: added
  `door_entry_flag_t: !input door_open_asserts_occupancy` in `trigger_variables` and a
  `homeassistant` `start` trigger (`id: ha_start_door_entry`) with
  `enabled: "{{ door_entry_flag_t }}"`, so the start trigger is attached only when
  `door_open_asserts_occupancy` is `true` (default behavior when disabled is untouched).
  `force_occupied` (block 2) and `manual_occupied` (block 3) re-assert on `ha_start_door_entry`
  just as they do on any other trigger.
- **Reconcile door-entry pending block (3b)** placed immediately after block 3 (`manual_occupied`)
  and before block 4 (`motion_on`): gated on `door_entry_enabled`, inspects live state on every
  trigger (including `ha_start_door_entry`) to self-heal after `mode: restart` kills and Home
  Assistant restarts. If pending is `on` and `exit_eval_timer` is `idle`, it restarts
  `exit_eval_timer` with `door_entry_duration` when occupancy is `on` (except the timer's own
  finish), or turns pending `off` when occupancy is `off`. Block 2 (`force_occupied` `on`) cancels
  `exit_eval_timer` and stops before reconcile, and `automation_override` halts all runs; pending
  is reconciled on the next trigger after they end.
- **Door-entry assertion block (5a)** after block 5: when `door_entry_enabled` and a transition
  or seal door transitions into open (`from_state` is present and not already open, so
  attribute-only updates while open do not re-trigger, while `unknown`/`unavailable` to open
  still counts) while the room is vacant (or pending is already `on`), executes in order:
  turns the pending helper on, starts `exit_eval_timer` for `door_entry_duration`, turns
  occupancy on, and starts the failsafe timer (if enabled) without stamping `last_motion`.
- **Door-entry timeout clear block (5a2)** immediately before block 5b: on `exit_eval_done`,
  when `door_entry_enabled`, pending is `on`, occupancy is `on`, motion is `off`, no
  `force_occupied` or `manual_occupied` helper is `on`, and mmWave is clear, turns occupancy
  and the pending helper off, cancels the failsafe timer, and clears the latch (regardless of
  seal state, since no occupant was ever detected inside). If a run reaches 5a2 and those clear
  conditions do not hold (for example, motion is `on`, `manual_occupied` is `on`, or mmWave is
  blocking), a fallback option in the same `choose` clears the pending helper so the room is
  promoted to normal occupancy and pending cannot remain stale to suppress block 5. (Block 2
  cancels the timer and stops while `force_occupied` is `on`, and `automation_override` halts
  all runs; pending is reconciled on the next trigger after they end.)
- **Package template example**: added a commented-out `room_slug_door_entry_pending`
  `input_boolean` entry to `witb_plus_package_template.yaml`.

### Changed

- **Block 5 (door-open exit timer)** now skips starting the normal `exit_timeout_seconds`
  evaluation timer while `door_entry_enabled` and the pending helper is `on`, so repeated
  door openings during the pending window restart the short door-entry timer instead.
- **Motion (`motion_on`, block 4) and mmWave (`mmwave_on`, block 4b)** clear the pending helper
  via a guarded `choose` once occupancy is asserted or refreshed, promoting door-only
  occupancy to normal occupancy while preserving `exit_eval_timer` cancellation.
- **All occupancy-clear paths** (`exit_eval_done` block 5b, `motion_off_for` block 6,
  `mmwave_off_for` block 6b, and failsafe safe-clear and deadlock-break in block 8) now also
  clear the pending helper via a guarded `choose` when `door_entry_enabled`.
- **Blueprint version and description** bumped to `4.5.0` with a summary of the opt-in
  door-entry occupancy path; default behavior remains identical to `4.4.1`.

---

## [4.4.1] — 2026-10-22 — Sliders are the fallback for helpers

### Fixed

- `failsafe_minutes` and `entry_window_seconds` were declared but never read; the helper fallbacks were
  the literals 180 and 15. They are now the fallback for `failsafe_timeout_helper` and
  `entry_window_helper`. The helper still wins when it is set and has a numeric value, so rooms that set
  the helper behave the same. Rooms that leave the helper unset now use their slider value instead of
  180 / 15 (same as the defaults unless changed).
- Input descriptions updated to say the helper overrides the slider and the slider is the fallback.

---

## [4.4.0] — 2026-03-25 — Enum Door Sensor Support

### Added

- **Dual door sensor type support** — `seal_door` and `transition_doors` inputs now
  accept both the classic `binary_sensor` (device_class: door, `on`/`off`) and the
  new HA `sensor` enum type (device_class: enum, states: `Open` / `Tilted` / `Closed`).

  Mapping used throughout the blueprint:
  | Sensor type | Closed | Open / Tilted |
  |---|---|---|
  | `binary_sensor` | `off` | `on` |
  | `sensor` (enum) | `Closed` | `Open` or `Tilted` |

  `Tilted` is treated as open everywhere — a tilted door is not sealed, so occupancy
  clearing is not blocked and the door-open exit path fires normally.

### Changed

- **Input selectors updated** — `seal_door` and `transition_doors` now use `filter:`
  with two entries (`binary_sensor / device_class: door` and `sensor / device_class: enum`)
  so both sensor types appear in the entity picker.

- **13 state-check locations updated** across the blueprint:
  - Top-level `variables:` — `sealed_now` and `any_transition_open`
  - Block 1 (latch sync action template)
  - Block 1c (exit mark `trigger.to_state.state` check)
  - Block 2 (force_occupied latch condition)
  - Block 3 (manual_occupied latch condition)
  - Block 4 (motion_on — entry gating seal check + latch condition)
  - Block 4b (mmwave_on — entry gating seal check + latch condition)
  - Block 5 (door-open exit timer start — `trigger.to_state.state` check)
  - Block 5b runtime recompute — `sealed_now_rt` and `any_transition_open_rt`

  Pattern used everywhere:
  ```jinja
  {# sealed (door closed) #}
  states(seal) in ['off', 'Closed']

  {# open (door open or tilted) #}
  states(d) in ['on', 'Open', 'Tilted']

  {# trigger fired on door opening #}
  trigger.to_state.state in ['on', 'Open', 'Tilted']
  ```

### No package template changes

- Door sensor type is an automation input concern only. Package helpers
  (`input_boolean`, `input_datetime`, `timer`, template sensors) are unaffected.

---

## [4.3.0] — 2026-03-24 — Activity Room Idle Support (`allow_idle_when_sealed`)

### Added

- **`allow_idle_when_sealed` input (boolean, default `false`)** — new input in the
  `Clearing & Timeouts` section. When `true`, the room is allowed to clear occupancy
  on motion timeout even if the seal door is currently closed. Designed for **activity
  rooms** (garage, laundry) where motion off reliably means the room is empty
  regardless of door state.

  Leave `false` (default) for **presence rooms** (bedroom, bathroom, closet, toilet)
  where a closed door signals a still occupant and PIR may miss them.

  Recommended per-room settings:
  | Room | `allow_idle_when_sealed` |
  |---|---|
  | Garage | `true` — passing through or working; motion off = gone |
  | Laundry | `true` — nobody stands still in laundry |
  | Half Bath | `false` — sealed = privacy, PIR may miss stillness |
  | Closet | `false` — sealed = someone may be browsing quietly |
  | Master Bath Toilet | `false` — small sealed space, stillness is normal |
  | Master Bedroom | `false` — sleeping = zero motion + sealed |

### Fixed

- **BUG: `motion_off_for` never cleared a sealed room with `exit_recent` active.**
  In `motion_off_for` (block 6), `exit_recent` was correctly satisfying the
  "door seen open" condition but a subsequent unconditional `not sealed_now` check
  was blocking the clear — even though the door had already closed behind the
  departing person. This caused rooms like the garage to stay occupied indefinitely
  after a normal exit until the failsafe fired (up to 2 hours). Fixed by replacing
  the bare `not sealed_now` guard with `(not sealed_now) or idle_when_sealed` across
  all four clearing paths.

### Changed

- **All four clearing paths updated** to respect `idle_when_sealed`:
  - `motion_off_for` (block 6) — `not sealed_now` → `(not sealed_now) or idle_when_sealed`
  - `exit_eval_done` (block 5b) — same, on `sealed_now_rt`
  - `mmwave_off_for` (block 6b) — same
  - Failsafe Condition A (block 8) — both the `exit_recent` substitute check and the
    unconditional seal guard updated

### No package template changes

- `allow_idle_when_sealed` is a blueprint input set in the automation UI, not a
  runtime helper. No new package helpers are required.

---

## [4.2.4] — 2026-03-09 — Seal Door Guard Hardening

### Fixed

- **FIX #11 — Seal door closed ALWAYS blocks clearing.** `exit_recent` no longer
  overrides the sealed door guard. Previously an active exit-recent window could allow
  clearing even when the seal door was closed, risking lights/fan turning off on a
  sleeping occupant. The sealed condition is now an unconditional guard across all
  three clearing paths: `exit_eval_done`, `fail_safe_done`, and the deadlock break.

---

## [4.2.3] — 2026-03-09 — force_occupied Multi-Helper Support

### Added

- **`force_occupied` now accepts multiple helpers** (list or single entity). `force_on`
  is `true` if ANY configured helper is ON. Runtime recomputation added at evaluation
  time so a still-active force helper blocks clearing even after the exit eval timer
  delay fires.

---

## [4.2.2] — 2026-03-09 — manual_occupied Multi-Helper Support

### Added

- **`manual_occupied` now accepts multiple helpers** (list or single entity). `manual_on`
  is `true` if ANY configured helper is ON. Runtime recomputation added at evaluation
  time so a still-active manual-occupied helper blocks clearing even after the exit eval
  timer delay fires.
- **`min_version` bumped to `2026.3.0`** to reflect selector features used.

---

## [4.2.0] — 2026-02-26 — Reliability Fixes

### Fixed
- **FIX #1 — Duplicate triggers removed:** `transition_open` and `seal_open` triggers
  removed. Door-open logic now uses `trigger.to_state.state == 'on'` checks inside
  the `transition_change` / `seal_change` blocks to eliminate double-execution races
  under `mode: restart`.

- **FIX #2 — Timer-based exit evaluation (non-blocking):** Block 5 now starts a
  dedicated `exit_eval_timer` instead of blocking with `wait_template`. The automation
  run completes immediately. When the timer fires, a new run evaluates whether to
  clear occupancy. Motion returning before the timer fires cancels it cleanly.
  This allows `mode: restart` to be used (fast, non-blocking) and eliminates stale
  queued evaluations from piling up.

- **FIX #3 — `exit_recent` recomputed post-delay:** The `exit_eval_done` handler
  recalculates `exit_recent_rt` at runtime so an expired exit window is never treated
  as still-recent at evaluation time.

- **FIX #4 — Deadlock break guards `force_occupied`:** Condition B of the failsafe
  (hard deadlock break) no longer clears occupancy when `force_occupied` is ON.
  A forced-occupied room cannot be cleared by the motion-idle deadlock path.

- **FIX #5 — Latch sync gated to relevant triggers:** Action 1 (latch sync) only
  fires on door/seal/motion triggers, preventing churn on failsafe, override, and
  force-change events.

- **FIX #6 — mmWave uses `platform: state` triggers:** Replaced unreliable template
  triggers with proper `platform: state` triggers for `mmwave_on` / `mmwave_off_for`.
  Template triggers without a watched `entity_id` can miss transitions.

- **FIX #7 — Optional entity triggers safely ignored:** Control triggers
  (override/force/manual) use empty-list inputs that HA 2024.4+ skips cleanly when
  the helper is not configured.

- **FIX #8 — `fs_duration_hms` capped at 99 hours:** Prevents invalid timer strings
  for durations ≥ 100 hours. The slider max of 5940 min (99h) makes this a safety
  net, but the cap is enforced in the template regardless.

- **FIX #9 — Shared "assert occupied" logic:** Occupancy-assertion steps are now
  consistently structured across all assert paths (motion, mmWave, force, manual),
  reducing divergence and future maintenance surface.

- **FIX #10 — `seconds_since_door` precision:** Removed `| int` truncation from
  `now().timestamp()` so sub-second precision is preserved. This matters for short
  entry windows (5–15 s) where integer truncation could cause boundary misses.

---

## [4.0.5] — prior release — Feature baseline

### Features
- **PIR-based occupancy assertion** with configurable exit timeout.
- **Transition door semantics:** one or more doors representing boundary crossings.
  A door-open + motion-off path drives exit evaluation.
- **Seal door semantics:** main/privacy door. When CLOSED, clearing is blocked
  (protects sleeping or still occupants).
- **mmWave support (optional):** Can block clearing while ON and/or assert occupancy.
  Recommended: blocks-clear only, to avoid cross-room false positives.
- **Failsafe timer (optional):** Prevents permanently stuck occupied states.
  Safe behavior: never clears while seal door is CLOSED; restarts instead.
  Hard deadlock break at 1.5× failsafe duration when motion has been off that long.
- **Force Occupied:** Pins the room occupied; blocks all clearing paths including
  the failsafe deadlock break.
- **Manual Occupied:** Asserts occupancy but still allows normal exit-based clearing.
- **Automation Override:** When ON, the automation does nothing (full manual handoff).
- **Entry gating (optional):** Prevents walk-by false positives on open-door sightlines.
  Motion only asserts occupancy if a door event occurred within `entry_window_seconds`,
  or if the seal door is closed, or if the room is already occupied.
- **"Door closes behind you" path (optional):** Supports bedroom/garage-style exits
  where the door closes after you leave. Uses `last_exit_door_helper` and a
  configurable `exit_recent_window_seconds` to allow clearing after close.
- **Latch helper (optional debug):** `input_boolean` that mirrors "sealed + occupied"
  state for dashboard debugging.

---

## Roadmap / known considerations
- `entry_window_helper` currently lives inside the `failsafe` input section in the UI.
  This is a cosmetic placement issue — it will move to the `entry_gating` section in
  a future release.
- Per-room package scaffolding (all required helpers pre-created) is planned as a
  companion template to reduce first-time setup friction.
- A `last_mmwave_helper` (input_datetime) for mmWave-specific idle tracking is under
  consideration for rooms where PIR coverage is poor.
