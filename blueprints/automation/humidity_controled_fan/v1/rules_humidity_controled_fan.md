# Rules — humidity_controled_fan

Behavioral rules governing `humidity_controled_fan.yaml`. These are the
invariants the blueprint enforces regardless of which trigger fires.

---

## Trigger rules

1. **Turn ON trigger** — fires when `delta_sensor` rises above `on_threshold`
   and stays there for `on_for_seconds`. Uses `numeric_state: above` + `for:`.
2. **Turn OFF trigger** — fires when `delta_sensor` falls below `off_threshold`
   and stays there for `off_for_seconds`. Uses `numeric_state: below` + `for:`.
3. **Failsafe trigger** — fires when `fan_entity` has been in state `on` for
   `max_run_seconds`. Forces a turn-off regardless of humidity level (gated by
   `owner_tag` when configured).
4. **HA Start trigger** — fires once on `homeassistant: start`. Initiates
   startup state correction and manual-cap recovery after a 30-second settling
   delay.
5. **Fan ON trigger (`fan_on`)** — enabled whenever `owner_tag` is configured.
   Fires only when `fan_entity` transitions `from: "off"` to `"on"`. Treats the
   start as owned only when `owner_tag` is `on` (with a valid state) **and**
   `trigger.to_state.context.id == states[owner_tag].context.id` (positive
   attribution within HA's ~5-second entity context window). Anything else —
   including a missing/stale tag, a late report beyond ~5 seconds, a user
   context, or a device that does not propagate command context — clears any
   `on` `owner_tag` and, when `manual_cap_timer` and `manual_max_run_minutes > 0`
   are configured, starts (or restarts) `manual_cap_timer` for the full cap.
   (Known limit: a physical switch press within ~5 s of a dropped automatic `turn_on` on an integration without its own update origin, e.g. Z-Wave JS, may inherit the automation's context and read as owned; later presses read as manual.)
6. **Fan OFF trigger (`fan_off`)** — enabled when `owner_tag` is configured.
   Fires when `fan_entity` transitions to `off` with `not_from: [unknown,
   unavailable]`; clears `owner_tag` and cancels `manual_cap_timer` (if
   configured).
7. **Manual cap finished trigger (`manual_cap_done`)** — enabled when
   `owner_tag`, `manual_cap_timer`, and `manual_max_run_minutes > 0` are all
   configured. Fires on `timer.finished` for `manual_cap_timer` and turns the
   fan off if still `on` and `owner_tag` is not `on`.

---

## Turn ON rules

5. **Turn ON** fires only when all conditions are met:
   - Trigger ID is `turn_on`
   - Not currently inside the night quiet window (or night mode is disabled)
   - Sensor restore suppression passes (see rule 8)
   - Either `fan_entity` is currently `off`, or (`owner_tag` is set AND
     `claim_if_already_on` is `true` AND `fan_entity` is `on`)
6. If `fan_entity` is `off` and `owner_tag` is set, any stale `on` state on
   `owner_tag` is turned `off` first so `owner_tag` is written with the
   current run's context, then `owner_tag` is turned `on` **before** calling
   `homeassistant.turn_on` on `fan_entity` (so the resulting `fan_on` trigger
   sees matching context ids under `mode: restart`). The automation then waits
   up to 30 seconds (`wait_template`, `continue_on_timeout: true`) for
   `fan_entity` to report `on`; if `fan_entity` is still not `on`, `owner_tag`
   is rolled back `off`.
   If `fan_entity` is already `on`:
   - When `owner_tag` is empty or `claim_if_already_on` is `false`, the branch
     exits silently — no service call is made.
   - When `owner_tag` is set and `claim_if_already_on` is `true`, only
     `owner_tag` is turned `on` (no `homeassistant.turn_on` call).
7. If inside the night quiet window, the turn-on is suppressed entirely.
   The trigger is consumed and no fan action occurs.
8. **Sensor restore suppression** (`suppress_turn_on_after_sensor_restore`,
   default `true`) — if enabled, turn-on is suppressed when
   `trigger.from_state.state` is `unknown` or `unavailable`. This detects the
   scenario where the sensor just restored from HA restart or a sensor
   reconnect. When suppressed the trigger is consumed with no fan action.
   Disable if you want turn-on to proceed immediately after any sensor
   reconnect.

---

## Turn OFF rules

8. **Turn OFF** fires only when all conditions are met:
   - Trigger ID is `turn_off`
   - `fan_entity` has been in state `on` for at least `min_run_seconds`
   - Either `owner_tag` is empty, or `owner_tag` is `on`
9. **Minimum runtime guard** — the fan cannot be turned off before it has
   been on for `min_run_seconds` (default: 300 s). If the delta drops
   quickly, the turn-off branch blocks until `min_run_seconds` is satisfied.
10. Night mode does **not** suppress turn-off — if a shower ran right before
    the quiet window started, the fan must be allowed to finish clearing the
    room rather than get stuck on until morning.
10a. `turn_off` does **not** clear `owner_tag` before calling
    `homeassistant.turn_off`; the `fan_off` trigger clears `owner_tag` once
    `fan_entity` reports `off`.

---

## Failsafe rules

11. **Failsafe** turns the fan off unconditionally after `max_run_seconds`
    (default: 5400 s / 90 min) of continuous operation.
12. The failsafe fires even if `delta_sensor` is unavailable or stuck above
    `off_threshold`. It is the only path that can override a stuck sensor.
13. When `owner_tag` is empty, trigger ID `failsafe` turns the fan off
    unconditionally. When `owner_tag` is set, `failsafe` turns the fan off
    only while `owner_tag` is `on` (manual fans are governed by the manual cap
    instead).

---

## Night mode rules

14. Night mode is disabled by default (`night_mode_enabled: false`).
    When disabled, all turn-on actions proceed normally at any hour.
15. When enabled, the quiet window is defined by `night_start` and `night_end`.
16. **Overnight span support** — if `night_start > night_end` (e.g. 22:00 →
    07:00), the window wraps midnight: active when `t >= night_start OR
    t < night_end`. If `night_start <= night_end`, the window is same-day:
    active when `night_start <= t < night_end`.
17. The night window check (`_in_night_window`) is computed as an **action-step
    variable** on every run so `now()` is always the real current time, not
    the time the automation was last loaded.

---

## HA startup rules

18. On HA restart, the automation waits **30 seconds** (hardcoded) for sensors
    and integrations to finish restoring before reading any state.
19. **Startup reconciliation** — after the settling delay, if `fan_entity` is
    `off`, an `on` `owner_tag` (when set) is turned `off` and an `active`
    `manual_cap_timer` (when set) is cancelled.
20. **Turn-OFF correction** — after the settling delay, if `delta_sensor` is
    below `off_threshold`, `fan_entity` is `on`, and (`owner_tag` is empty or
    `owner_tag` is `on`), the fan is turned off. This path is always active
    regardless of `ha_start_allow_turn_on`.
21. **Turn-ON correction** — after the settling delay, if `delta_sensor` is
    above `on_threshold` AND `fan_entity` is `off`, when
    `ha_start_allow_turn_on: true`, `owner_tag` (when set) is cycled `off` if
    already `on` and turned `on` before `homeassistant.turn_on`, followed by
    the 30-second confirmation wait and rollback if `fan_entity` is not `on`.
22. **Manual cap recovery** — after the settling delay, if `owner_tag` and
    `manual_cap_timer` are set with `manual_max_run_minutes > 0`, `fan_entity`
    is `on`, `owner_tag` is not `on`, and `manual_cap_timer` is `idle`, the
    cap timer is started for `manual_max_run_minutes`. Active restored timers
    are left running.
21. Night mode is respected during startup turn-ON correction — if the restart
    settles inside the quiet window, turn-on is suppressed even when
    `ha_start_allow_turn_on` is enabled. Turn-OFF correction is not blocked
    by night mode.
22. The night window for startup is **re-evaluated after the 30-second delay**,
    not at trigger time. A restart at 21:59 that takes 30 seconds to settle
    will correctly be inside the 22:00 night window.

---

## Execution mode rules

23. **`mode: restart`** — if a new trigger fires while any sequence is in
    progress, the current run is canceled and a new run starts immediately
    with the latest trigger context. Latest sensor state always wins.
