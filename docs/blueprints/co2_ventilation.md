# CO2 Ventilation

Implementation documentation for `co2_ventilation.yaml` (`v1.5.0`).

## Scope

Turns on one or more configured exhaust fans (`switch`, `fan`, or `light`) and/or thermostat HVAC fans (`climate` via `climate.set_fan_mode`) when room CO2 exceeds `co2_on_threshold` during a configurable sleep window (or, with the optional day profile, around the clock with separate day settings outside the window), on an optional daily scheduled flush, or while configured open sensors (windows/doors) remain open (optionally gated by `open_co2_floor` and `open_co2_floor_band`). Tracks per-device ownership in a dedicated `input_text` helper (with optional peer coordination via `hvac_peer_states` when multiple instances share a thermostat) so it only ever turns off exhaust fans or resets thermostat fan modes when no instance or manual user owns them, surviving Home Assistant restarts and automation reloads.

- **Does:** Write and verify `run_state` before commanding targets, turn on available `off` exhaust fans and set available `hvac_fan_off_mode` thermostats to `hvac_fan_on_mode` on CO2 trigger, schedule, or open sensors (and join `hvac_fan_on_mode` thermostats into `h` without re-sending when listed in a peer `hvac_peer_states` helper's `h`), verify and retry once (`5 s` settle) while never re-sending to or retaining ownership of exhaust fans reversed externally or thermostats moved to a third `fan_mode`, persist ownership (`f`/`h`), pending-off/reset (`o`/`ho`), actuation anchor `a`, deadlines, cooldown, and open-sensor spent lock (`x`) in `run_state` JSON, validate stored IDs against `fans` and `hvac_fans`, drop ownership on external changes, track unresolved stop targets in `o` / `ho` until recovery/`off`/`off_mode` (or drop `ho` when owned by a peer), stop cleanly on `run_end` / `co2_low` / `window_end` / `all_closed` / `co2_floor_low` (persisting `h: []` before re-reading `hvac_peer_states` and skipping thermostat reset while a peer `h` still owns it, including on `CV-R1`/`CV-R2` restart/reload reconciliation and cold-start open-sensor reconciliation), log start/extend/stop (including open sensor names) to Logbook, and enforce `automation_override`, `blocking_entities`, and `extra_conditions` on starts without stranding active runs.
- **Does not:** Turn off exhaust fans already `on` or thermostats already at `hvac_fan_on_mode` with no peer owner (or in a third mode) when the run starts, write to peer `run_state` helpers, read `ho` from peers, modify thermostat `hvac_mode` or temperature set points, fight manual/external turn-offs or third-mode fan changes, read settings from dashboard helpers, or send push notifications in `v1.5.0`.

## Source

- Blueprint: `blueprints/automation/co2_ventilation/v1/co2_ventilation.yaml`
- Package template: [`blueprints/automation/co2_ventilation/v1/co2_ventilation_package_template.yaml`](../../blueprints/automation/co2_ventilation/v1/co2_ventilation_package_template.yaml)
- Family README: `blueprints/automation/co2_ventilation/README.md`
- Version README: `blueprints/automation/co2_ventilation/v1/README_co2_ventilation_v1.md`
- Changelog: `blueprints/automation/co2_ventilation/v1/CHANGELOG_co2_ventilation.md`
- Runtime test: `tests/co2_ventilation_runtime.py`
- Examples: `examples/co2_ventilation/example_co2_ventilation_automation.yaml`, `examples/co2_ventilation/example_co2_day_profile_automation.yaml`, `examples/co2_ventilation/example_window_ventilation_automation.yaml`

## Min HA Version

`2026.12.1`.

## Inputs

### Sensor, Fans & State

| Input | Type | Default | Purpose |
|---|---|---|---|
| `co2_sensor` | `entity` (`sensor`, `carbon_dioxide`) | `[]` | Optional CO2 sensor entity (ppm) for CO2 triggers, `open_co2_floor`, and Logbook messages. Leave empty for open-sensor or schedule-only instances; warns once per trigger and skips CO2/floor if `co2_enabled` is ON or `open_co2_floor > 0` without a sensor. |
| `fans` | `entity` (`switch` / `fan` / `light`, multiple) | `[]` | Optional exhaust fan entities to manage; only `off` available fans are owned. |
| `run_state` | `entity` (`input_text`) | required | Dedicated `input_text` (`max: 255`, no `initial:`) storing active run JSON. |

### HVAC fan (optional, collapsed)

| Input | Type | Default | Purpose |
|---|---|---|---|
| `hvac_fans` | `entity` (`climate`, multiple) | `[]` | Optional thermostat entities to manage via `climate.set_fan_mode`; thermostats at `hvac_fan_off_mode` are commanded and owned, and thermostats at `hvac_fan_on_mode` join `h` without commanding only when listed in a peer's `h` via `hvac_peer_states`. Configure `fans`, `hvac_fans`, or both (if both are empty, every trigger logs one warning per trigger and no-ops). |
| `hvac_fan_on_mode` | `text` | `"on"` | `fan_mode` value set while ventilating (must match the thermostat's `fan_modes` list). |
| `hvac_fan_off_mode` | `text` | `"auto"` | `fan_mode` expected before starting and restored at stop (must match the thermostat's `fan_modes` list). |
| `hvac_peer_states` | `entity` (`input_text`, multiple) | `[]` | Optional `run_state` helpers of other CO2 Ventilation instances sharing the same thermostat(s). Reads only peer `h` lists (`from_json({})`, ignoring own `run_state`, treating unavailable/unparsable/non-mapping peers as not owning); empty leaves `v1.3.0` behaviour unchanged. |

### CO2 Trigger

| Input | Type | Default | Purpose |
|---|---|---|---|
| `co2_enabled` | `boolean` | `true` | Enables CO2-based runs (`co2_high`, `window_start`, `co2_low`). |
| `co2_on_threshold` | `number` (`400–5000`, `ppm`) | `1000` | Start CO2 ventilation when CO2 rises above this threshold. |
| `co2_on_for` | `duration` | `00:10:00` | How long CO2 must stay above `co2_on_threshold` before `co2_high` fires. With the day profile on, counts only while the night profile is active (inside the sleep window). |
| `co2_off_threshold` | `number` (`300–4999`, `ppm`) | `800` | Stop CO2 run early when CO2 falls below this value (must be below `co2_on_threshold`). |
| `co2_off_for` | `duration` | `00:05:00` | How long CO2 must stay below `co2_off_threshold` before `co2_low` fires. With the day profile on, counts only while the night profile is active (inside the sleep window). |
| `min_run` | `duration` | `00:10:00` | Minimum CO2 runtime before `co2_low` may stop it early. |
| `max_run` | `duration` | `00:30:00` | Maximum duration for a CO2-started run. |

### Day Profile (optional, collapsed)

| Input | Type | Default | Purpose |
|---|---|---|---|
| `day_profile_enabled` | `boolean` | `false` | When ON, CO2 runs are allowed around the clock: night settings apply inside the sleep window, day settings outside it. OFF preserves `v1.4.0` behaviour; ignored when `window_start == window_end` (all day). |
| `day_co2_on_threshold` | `number` (`400–5000`, `ppm`) | `1000` | Start CO2 ventilation when CO2 rises above this level outside the sleep window. |
| `day_co2_on_for` | `duration` | `00:10:00` | How long CO2 must stay above `day_co2_on_threshold` before `co2_high_day` fires. Counts only while the day profile is active (outside the sleep window). |
| `day_co2_off_threshold` | `number` (`300–4999`, `ppm`) | `800` | Stop a day CO2 run early when CO2 falls below this value (must be below `day_co2_on_threshold`). |
| `day_co2_off_for` | `duration` | `00:05:00` | How long CO2 must stay below `day_co2_off_threshold` before `co2_low_day` fires. Counts only while the day profile is active (outside the sleep window). |
| `day_min_run` | `duration` | `00:10:00` | Day minimum CO2 runtime before `co2_low` may stop it early. |
| `day_max_run` | `duration` | `00:30:00` | Day maximum duration for a CO2-started run. |
| `day_cooldown` | `duration` | `00:30:00` | Day minimum wait after a run stops before day CO2 triggers may start another run. |

### Sleep Window

| Input | Type | Default | Purpose |
|---|---|---|---|
| `window_start` | `time` | `"22:00:00"` | Daily start of the CO2 trigger window (`== window_end` means all day). |
| `window_end` | `time` | `"07:00:00"` | Daily end of the CO2 trigger window (`start > end` crosses midnight). |

### Scheduled Flush

| Input | Type | Default | Purpose |
|---|---|---|---|
| `schedule_enabled` | `boolean` | `true` | Enables the daily scheduled ventilation run. |
| `schedule_time` | `time` | `"03:00:00"` | Time of day to run the scheduled flush. |
| `schedule_duration` | `duration` | `00:30:00` | Duration of the scheduled run (extends an active CO2 run to at least `now + schedule_duration`). |

### Open sensors (optional, collapsed)

| Input | Type | Default | Purpose |
|---|---|---|---|
| `open_sensors` | `entity` (`binary_sensor`, multiple) | `[]` | Optional open sensors (e.g., windows or doors). Any sensor in state `"on"` counts as open (`unavailable`/`unknown` counts as not open). |
| `open_for` | `duration` | `00:02:00` | How long a sensor must stay `"on"` before starting or extending an open-sensor run. |
| `closed_for` | `duration` | `00:05:00` | How long all `open_sensors` must remain not `"on"` before stopping an open run and clearing `x`. |
| `open_max_run` | `duration` | `02:00:00` | Maximum duration for an `"open"` run (if reached while a sensor is still `"on"`, sets `x = 1`). |
| `open_co2_floor` | `number` (`0–5000`, `ppm`) | `0` | Optional CO2 floor (`0` = disabled); when `> 0`, fresh `opened` starts require `co2_sensor >= floor` (automatic starts/restarts require `floor + open_co2_floor_band`; fail-open if `unavailable`/`unknown`) and open runs stop via `co2_floor_low` below `floor`. |
| `open_co2_floor_band` | `number` (`0–1000`, `ppm`) | `0` | Optional hysteresis band (ppm) added above `open_co2_floor` for automatic open-sensor starts/restarts (`co2_floor_high`, `ha_start` cold start/reload, `manual`, `override_off`, `blocker_released`); `0` disables the band (`v1.2.0` behaviour). |
| `open_co2_floor_for` | `duration` | `00:05:00` | Hold duration CO2 must stay below `open_co2_floor` to stop (`co2_floor_low`) or at/above `open_co2_floor + open_co2_floor_band` to restart (`co2_floor_high`). |

### Spacing & Cooldown (optional)

| Input | Type | Default | Purpose |
|---|---|---|---|
| `cooldown` | `duration` | `00:30:00` | Minimum wait after a run stops before CO2 triggers may start another run (schedule ignores cooldown). |

### Controls & Gating (optional)

| Input | Type | Default | Purpose |
|---|---|---|---|
| `automation_override` | `entity` (`input_boolean`) | `[]` | When `on`, blocks new starts/reconciles while allowing active runs to stop; reconciles on `on` → `off`. |
| `blocking_entities` | `entity` (`input_boolean` / `binary_sensor`, multiple) | `[]` | While any is `on`, blocks new starts/reconciles while allowing active runs to stop; reconciles when all clear. |
| `extra_conditions` | `condition` | `[]` | Optional extra conditions checked before starting a run. |

## Behavior

- **Mode:** `queued` (`max: 10`, `max_exceeded: silent`) so concurrent `fan_change`, `hvac_fan_change`, boundary, and trigger events update the `run_state` JSON in order without clobbering each other.
- **Persistent state (`run_state`):** Compact JSON `{"f":[<owned fan ids>],"o":[<pending-off fan ids>],"h":[<owned climate ids>],"ho":[<pending-reset climate ids>],"r":"co2"|"sched"|"open","s":<start ts>,"a":<last actuation ts>,"u":<end-by ts>,"n":<cooldown-until ts>,"x":0|1}` (`h` and `ho` are omitted when `hvac_fans` is empty and no `h`/`ho` values exist, and `x` is omitted when `open_sensors` is empty, keeping `v1.0.0`/`v1.1.0` JSON byte lengths identical; `a` records the latest exhaust-fan actuation or `ha_start`/`automation_reloaded` refresh for `f`, falling back to `s`). Empty or corrupt JSON is treated as idle, and an active record (`f` or `h` non-empty) with missing or `<= 0` `u` is treated as expired. Stored IDs are validated against `fans` (`f`/`o`) and `hvac_fans` (`h`/`ho`); stale, foreign, or malformed entries are discarded with a `system_log.write` warning and never commanded. If both `fans` and `hvac_fans` are empty, every trigger logs one `system_log.write` warning and exits cleanly. If `co2_enabled` is ON or `open_co2_floor > 0` with no `co2_sensor` configured, each trigger logs one `system_log.write` warning and skips the CO2 path / ignores the floor while still running scheduled and open-sensor paths. If `run_state` itself is `unavailable`, the automation logs a warning and stops without commanding any device. Before writing or actuating targets, projected JSON length (including `o`, `ho`, `a`, and `x` when `open_sensors` is set) is checked against `min(255, helper max)`: over-limit new starts command nothing and log a warning (`system_log.write`), and scheduled/open extends add only targets that fit (logging skipped targets). Start/extend writes and verifies `input_text.set_value` (retrying once) BEFORE any `homeassistant.turn_on` or `climate.set_fan_mode`: if the write still fails, nothing is actuated; every target commanded stays owned in `f`/`h` (confirmed or not, unless reversed/changed externally during verify), so late confirmations are still turned off or reset at stop.
- **Triggers:**
  - `co2_high` / `co2_high_day`: `numeric_state` of `co2_sensor` above `co2_on_threshold` / `day_co2_on_threshold` for `co2_on_for` / `day_co2_on_for` (night trigger enabled when `co2_enabled` and `co2_sensor` is set; day trigger additionally requires `day_profile_enabled`). Day trigger ids are normalized to `co2_high`, and a high trigger only counts when the current CO2 passes the active profile's on threshold. With the day profile on, each profile uses only its own triggers: raw `co2_high` counts only while night is active, `co2_high_day` only while day is active.
  - `window_start`: `time` at `window_start` (enabled when `co2_enabled`; starts a CO2 run if `co2_sensor` is set, idle, CO2 is already above the active profile's on threshold, and not in cooldown; reconciles under the night profile when the day profile is on, stopping below the night off threshold).
  - `schedule`: `time` at `schedule_time` (enabled when `schedule_enabled`; ignores sleep window and cooldown; extends active runs).
  - `opened`: `state` of `open_sensors` `to: "on"` for `open_for` (enabled when `open_sensors` is non-empty; ignores sleep window and cooldown; requires `x == 0` and `co2_sensor >= open_co2_floor` or fail-open; starts idle runs until `now + open_max_run` or extends active `"co2"`/`"sched"` runs to `max(end_by, now + open_max_run)` with reason `"open"`, so `all_closed` or `co2_floor_low` can end an extended `"sched"` run early).
  - `all_closed`: `template` trigger when zero `open_sensors` are `"on"` continuously for `closed_for` (enabled when `open_sensors` is non-empty; stops `"open"` runs cleanly and clears `x` on any `all_closed` without stopping `"co2"` or `"sched"` runs; template triggers only fire on `false` → `true` transitions, so restarts/reloads rely on `ha_start` below).
  - `co2_floor_low`: `numeric_state` of `co2_sensor` below `open_co2_floor` for `open_co2_floor_for` (enabled when `open_sensors`, `open_co2_floor > 0`, and `co2_sensor` are set; stops only `"open"` runs and does not set `x`).
  - `co2_floor_high`: `template` trigger when `co2_sensor >= open_co2_floor + open_co2_floor_band` for `open_co2_floor_for` (enabled when `open_sensors`, `open_co2_floor > 0`, and `co2_sensor` are set; reconciles when idle, `x == 0`, and any open sensor has been `"on"` for `>= open_for`).
  - `co2_low` / `co2_low_day`: `numeric_state` of `co2_sensor` below `co2_off_threshold` / `day_co2_off_threshold` for `co2_off_for` / `day_co2_off_for` (enabled when `co2_enabled` and `co2_sensor` is set, day trigger additionally requires `day_profile_enabled`; stops only `"co2"` runs after the active profile's `min_run` when that profile's off threshold is below its on threshold; never stops `"open"` or `"sched"` runs). With the day profile on, raw `co2_low` counts only while night is active, `co2_low_day` only while day is active.
  - `run_end`: `template` (`now() >= u` or `u <= 0` when `f` or `h` is non-empty, ~1-minute resolution; stops any active run, and sets `x = 1` when stopping an `"open"` run with any open sensor still `"on"`).
  - `window_end`: `time` at `window_end` (stops active `"co2"` runs when `window_start != window_end` and the day profile is off; with the day profile on it reconciles under the day profile instead — stopping below the day off threshold past day `min_run`, continuing otherwise, and starting when idle, above the day on threshold, and not in cooldown; never stops `"open"` or `"sched"` runs).
  - `cooldown_end`: `template` trigger when idle (no `f`/`h`) with `n > 0` and `now >= n` (~1-minute resolution, modelled on `run_end`). Reconciles like `window_start` (starts when idle, above the active profile's on threshold, allowed, and not in cooldown) and never stops anything. Applies with the day profile on or off (behaviour change vs `v1.4.0`).
  - `fan_change`: `state` of `fans` (`not_to: [unavailable, unknown]`, ignoring attribute-only updates). Drops owned fans from `f` only when they transition to `off` externally and are still `off` at run time with `to_state.last_changed` newer than `a` (fallback `s`; every write of `a` rounds up to the next whole second via `ceil`) (with verified/retried `input_text.set_value` writes and a `system_log.write` warning if retry fails), so stale queued `'off'` events from a preceding stop cannot drop re-owned or unconfirmed fans even later in the same second; if the last owned target across `f` and `h` is dropped, ends the run, sets `n = now + cooldown`, and logs to Logbook. When an owned fan in `f` recovers `unavailable`/`unknown` → `on`, updates `a` = `ceil(now)` with a verified/retried write so stop won't skip it. For pending-off fans in `o`, `unavailable`/`unknown` → `on` turns the fan off (moving it out of `o` on success, or keeping it in `o` with a warning on failure), while `off` (still `off` at run time and `to_state.last_changed > a`) or foreign-context `off` → `on` drops it from `o` without turning it off. Own fan writes are dropped by the top-level condition matching exact `trigger.to_state.context.id == this.context.id` (child contexts where `parent_id` matches ours count as foreign).
  - `hvac_fan_change`: `state` of `hvac_fans` (`attribute: fan_mode`). Uses `fan_mode` value comparison at execution time rather than context IDs or trigger `to_state` payloads (ignoring `unavailable`/`unknown` or missing `fan_mode` updates so transient disconnects never drop ownership). For an owned thermostat in `h`, any current `fan_mode` other than `hvac_fan_on_mode` drops it from `h` independently per instance without fighting (verified/retried write; ending the run with cooldown `n` and Logbook entry if both `f` and `h` become empty). For a pending-reset thermostat in `ho`, if a peer `h` in `hvac_peer_states` currently lists it, it is dropped from `ho` (`info` log, no reset); otherwise current `fan_mode == hvac_fan_on_mode` triggers a reset to `hvac_fan_off_mode` (`5 s` verify + retry; staying `on_mode` or becoming `unavailable` keeps it in `ho` with a warning), while `hvac_fan_off_mode` or any third mode clears it from `ho` without overriding.
  - `override_off` and `blocker_released`: reconcile idle state for both CO2 (`window_start` rules) and open sensors (`on >= open_for`, `x == 0`, `co2_sensor >= open_co2_floor + open_co2_floor_band` or fail-open), and extend active `"co2"`/`"sched"` runs if an open sensor is eligible.
  - `ha_start` (`homeassistant` `start` and `automation_reloaded`) and manual runs (`Run actions`): on `ha_start`/`automation_reloaded`, refresh `a = ceil(now)` with a verified/retried write and 255 pre-check whenever `f` is non-empty (expired or not; skipped when only `h` is active) so HA state recreation does not trip the `fans` stop guard on either live runs or expiry stops; evaluate stops before starts (applying the same write-first `h: []` then peer-`h` re-read rule on stop): stop expired active runs (`now >= u` or missing/`<= 0` `u`), clear `x` and immediately stop active `"open"` runs (`all_closed`, without waiting for `closed_for`) if every open sensor is currently not `"on"`, immediately stop active `"open"` runs with `co2_floor_low` (without waiting `open_co2_floor_for` or setting `x`) when `open_co2_floor > 0` and `co2_sensor` is numeric and `< open_co2_floor`, immediately stop active `"co2"` runs with `co2_low` (without waiting `co2_off_for`) when `co2_enabled`, `min_run` has elapsed since `s`, `co2_off_threshold < co2_on_threshold`, and `co2_sensor` is numeric and `< co2_off_threshold` (leaving `"sched"` runs untouched), resolve pending-off fans in `o` and pending-reset thermostats in `ho` (dropping `ho` entries owned by a peer `h` without resetting), preserve other live active runs, and reconcile idle CO2 and open-sensor starts (requiring `co2_sensor >= open_co2_floor + open_co2_floor_band`; cold `homeassistant` `start` treats any currently `"on"` open sensor as having met `open_for`, while `automation_reloaded` and manual runs keep the real `last_changed >= open_for` rule).
- **Fan/thermostat commands, verify, & stop guard:** Records the command timestamp before calling `homeassistant.turn_on` / `homeassistant.turn_off` / `climate.set_fan_mode` per entity with `continue_on_error: true`, waits up to `5 s` (early exit once all targets match), and re-sends once, re-checking each target immediately before its own re-send.
  - **Exhaust fans (`fans`):** Across start, stop, and pending-off paths, any fan whose state changed after the command with a foreign context (including child contexts where `parent_id` matches ours) is excluded from the re-send, stays sticky in the run's reversal set even if it later becomes `unavailable`, and is dropped from ownership (`f` via a verified write on start; omitted from `o` on stop/pending-off). Stop and pending-off reversals (fan left `on`) warn; start reversals (fan left `off`) do not. At stop, any owned fan whose current `on` state began more than `120 s` after `a` with a foreign context is skipped with a warning.
  - **Thermostats (`hvac_fans`):** Ownership is `fan_mode` value-based without a `120 s` window; `hvac_mode` and temperature set points are never touched. On start/extend, thermostats at `hvac_fan_on_mode` listed in a peer's `h` join `h` without commanding. On stop when `hvac_peer_states` is set and `h`/`ho` has entries, `run_state` is written first (`h: []`) and peers are re-read in the same run; thermostats still listed in any peer's `h` skip reset (logged at `info`, not `warning`), while remaining targets reset. Any thermostat moving to a third mode (neither `hvac_fan_on_mode` nor `hvac_fan_off_mode`) during start, stop, or pending-reset verify is excluded from re-send and dropped from ownership (`h` or `ho`) without overriding. Thermostats that are `unavailable` or fail to confirm `hvac_fan_on_mode` at start (without third-mode reversal) stay owned in `h` with a warning; non-peer thermostats that are `unavailable`/missing `fan_mode` or remain at `hvac_fan_on_mode` after stop/pending-reset retry move/stay in `ho` while `h` clears and `n` is set, logging unresolved targets and their states via `system_log.write` (`logger: blueprints.co2_ventilation`).
- **Sensor unavailable:** `unavailable`/`unknown` `co2_sensor` blocks CO2 starts and `co2_low` / `co2_floor_low` stops, while open-sensor starts fail-open (`open_floor_ok` allows ventilation so a missing reading never blocks open-window ventilation); `run_end`, `window_end`, `all_closed`, and `schedule` still operate normally. `unavailable`/`unknown` open sensors count as not open.

## Controls Priority

1. **Automation Override (`automation_override` ON):** Blocks new starts and reconciles; active runs still finish normally and external `fan_change` still updates ownership. Reconciles on `on` → `off`.
2. **Blocking Entities (`blocking_entities`, any ON):** Blocks new starts and reconciles; active runs still finish normally. Reconciles when the last blocker turns `off`.
3. **Extra Conditions (`extra_conditions`):** Must pass before starting a run.

## Setup Order

1. Add the `input_text` helper (`max: 255`, no `initial:` so state survives restarts) from [`blueprints/automation/co2_ventilation/v1/co2_ventilation_package_template.yaml`](../../blueprints/automation/co2_ventilation/v1/co2_ventilation_package_template.yaml) (replacing `room_slug` and `Room Friendly Name`) to your packages or `configuration.yaml` and reload Input texts:

   ```yaml
   input_text:
     bedroom_co2_ventilation_state:
       name: Bedroom CO2 Ventilation State
       max: 255
       icon: mdi:fan-clock
   ```
2. Install `blueprints/automation/co2_ventilation/v1/co2_ventilation.yaml` (`min_version: 2026.12.1`).
3. Create an automation instance and bind `fans` and/or `hvac_fans` (matching your thermostat's exact `fan_modes` strings if using HVAC fans), `run_state`, (when multiple rooms share a thermostat) `hvac_peer_states`, and (if using CO2 triggers or `open_co2_floor`) `co2_sensor`.
4. Configure thresholds, sleep window, scheduled flush, optional `Open sensors`, and optional controls.
5. Trigger **Run actions** inside the sleep window (or with an open sensor held `>= open_for`) to verify reconciliation in Traces and Logbook.

## Known Limits (v1.5.0)

- **`input_text` 255-character limit (fails safe):** Home Assistant `input_text` helpers are limited to `255` characters (or the helper's `max` attribute, whichever is smaller), which fits roughly `4` fan/thermostat entity IDs depending on entity ID length (fewer when pending entries `o`/`ho` or open-sensor `x` are also present). The blueprint checks projected JSON length (including `o`, `ho`, `a`, and `x` when `open_sensors` is set) before writing or commanding any device and fails safe: an over-limit new start commands nothing and logs a `system_log.write` warning naming the automation, and a scheduled/open extend adds only targets that fit (logging any skipped targets). If `input_text.set_value` fails (and retry also fails) before start/extend, nothing is actuated and a warning is logged.
- **Open-sensor max-run lock (`x`, "spent"):** Reaching `open_max_run` (`run_end`) while any open sensor is still `"on"` sets `x = 1`, blocking new `"open"` starts/extends until `all_closed` fires (`x` survives restarts/reloads while any open sensor remains `"on"`). Because HA template triggers do not fire when already true at setup and a cold restart resets `last_changed` to boot time, on `ha_start` / `automation_reloaded` / manual run, if every open sensor is currently not `"on"`, `x` is cleared immediately and any active `"open"` run stops right away (without waiting for `closed_for`, since closed hold time is unknown across a restart); if any open sensor is `"on"`, both `x` and any active `"open"` run stay as they are (unless stopped by `run_end` or `co2_floor_low`).
- **Open-sensor CO2 floor & hysteresis band (`open_co2_floor` / `open_co2_floor_band`):** When `open_co2_floor > 0` and `co2_sensor` is `unavailable`/`unknown` (or not numeric), open-sensor starts are allowed (`fail-open`) and restart `co2_floor_low` checks leave active runs running so a missing reading never blocks ventilation; `co2_floor_low` requires a numeric reading `< open_co2_floor` (held for `open_co2_floor_for` live, or immediately on `ha_start` / `automation_reloaded` / manual). Setting `open_co2_floor_band > 0` requires `>= open_co2_floor + open_co2_floor_band` on `co2_floor_high` and every automatic open start/restart (`ha_start` cold start/reload, `manual`, `override_off`, `blocker_released`), while fresh `opened` events still start at `>= open_co2_floor`; `0` band uses time-only hysteresis via `open_co2_floor_for`.
- **`unavailable`/`unknown` open sensors:** Count as not open — cannot start an `"open"` run, do not block `all_closed`, and do not set `x = 1` on `run_end`. Sensors that are `unavailable`/`unknown` at `ha_start` / `automation_reloaded` (for example slow to initialize at startup) count as closed, so an active `"open"` run may stop and `x` clear; once the sensor recovers to `"on"`, `opened` restarts the run about `open_for` later (if gates pass).
- **Extending a `"sched"` run with an open start:** An open start that extends an active `"sched"` run switches reason `r` to `"open"`, so `all_closed` (or `co2_floor_low`) can end that run early before the original scheduled duration finishes.
- **`120 s` actuation window guard (`fans` only):** Stop never turns off an owned exhaust fan in `f` whose current `on` state started more than `120 s` after the latest actuation `a` (start, scheduled extend that turns fans on, owned-fan `unavailable` → `on` recovery, or `ha_start`/`automation_reloaded` refresh when `f` is non-empty; missing/invalid `a` falls back to `s`) unless that state's context matches this automation's context. This protects a manual restart after a failed drop write without stranding fans added by a later extend, recovering from `unavailable`, or surviving a restart/reload (where HA recreates state with a new `last_changed` and empty context); a foreign `off` → `on` within `120 s` of an actuation of that run still falls inside the guard window, and a confirmation arriving more than `120 s` after the last actuation `a` (with no restart) is skipped at stop with a `system_log.write` warning. Thermostat ownership (`h`) uses `fan_mode` value comparison instead of context/`a` windows and has no `120 s` guard.
- **Thermostat manual override inside the `5 s` start verify window:** A person who sets a thermostat's `fan_mode` to `hvac_fan_off_mode` and back to `hvac_fan_on_mode` (or leaves it at `hvac_fan_off_mode`, indistinguishable from a lost command) within the `5 s` start verify window is not detected: the re-send leaves `fan_mode` at `hvac_fan_on_mode`, ownership remains in `h`, and the thermostat is reset to `hvac_fan_off_mode` at run end.
- **Thermostat manual start while pending reset (`ho`):** A person setting `hvac_fan_on_mode` manually while a thermostat is pending reset in `ho` (after it was `unavailable` or unconfirmed at run end, before recovery clears `ho`) is treated as the unresolved run returning and resets `fan_mode` to `hvac_fan_off_mode`.
- **Thermostat queued `hvac_fan_change`:** If a person flips `fan_mode` from `hvac_fan_on_mode` to `hvac_fan_off_mode` and back to `hvac_fan_on_mode` while a queued `hvac_fan_change` waits, execution reads `hvac_fan_on_mode` and retains ownership in `h`.
- **Pending-off (`o`) & pending-reset (`ho`) recovery:** Fans in `o` remain pending until they report `unavailable`/`unknown` → `on`, are seen `off`, or `ha_start` / `automation_reloaded` / manual run executes (a foreign `off` → `on` drops from `o`). Thermostats in `ho` remain pending until seen at `hvac_fan_on_mode` (reset to `hvac_fan_off_mode`), `hvac_fan_off_mode` (cleared), or a third mode (cleared without overriding).
- **Device flap inside the verify window:** If a command is lost and the device goes `unavailable` then revives at its old state with a fresh context during the `5 s` verify wait, Home Assistant cannot distinguish that from a wall-switch press (device context without a `user_id`). On stop or pending-off recovery, the fan looks like a person's change, is dropped from ownership, and is left `on` with a `system_log.write` warning (`left on: changed outside this automation ...`); on start, it is dropped without a warning.
- **`co2_low` arriving before `min_run`:** Because `co2_low` / `co2_low_day` are `numeric_state` triggers (below the active profile's off threshold for its hold duration), if one arrives before that profile's `min_run` has elapsed it is ignored and does not re-fire while CO2 stays below the off threshold, so that run lasts until that profile's `max_run` (`run_end`) or `window_end` (`window_end` only stops when the day profile is off; unless CO2 rises to or above the off threshold and drops below it again).
- **Edge-triggered `co2_high` / `co2_high_day` (`numeric_state`):** each fires only when CO2 crosses from below to above its own threshold. After a run ends with CO2 still above the on threshold, a new CO2 run waits for CO2 to drop to or below that threshold and cross above it again, unless a reconcile trigger fires first (`cooldown_end` when idle cooldown expires, or a boundary/reconcile trigger such as `window_start`, `window_end` (day profile on), or `override_off`).
- `run_end` uses a `now()` template trigger with ~1-minute resolution, so runs may finish up to ~1 minute after `end_by`.
- If a profile's off threshold is `>=` its on threshold, that profile's `co2_low` early stops are suppressed and `max_run` bounds the run.
- `co2_sensor` returning from `unavailable` above `co2_on_threshold` re-arms `numeric_state`; the active-run and cooldown checks prevent duplicate starts.
- If Home Assistant is down across `schedule_time`, `ha_start` does not retroactively start a missed scheduled flush. On restart/reload/manual runs, active runs that expired or dropped below `open_co2_floor` / `co2_off_threshold` stop immediately; on cold `homeassistant` `start` when idle with any open sensor `"on"`, an `"open"` run starts immediately if all gates pass.
- **Sub-second external `off` after actuation:** Because every write of `a` rounds up to the next whole second (`ceil`), an external `off` occurring less than `1 s` after the automation's own actuation is treated as stale, so the fan remains recorded in `f` while `off` (harmless at stop because stop only turns off fans that are `on`).
- **Shared HVAC simultaneous stops & peer parse failures (`hvac_peer_states`):** At stop, this instance persists its cleared `h` before reading `hvac_peer_states` in the same action run so two instances stopping simultaneously cannot both skip resetting the thermostat; if both writes land before either reads, both send `hvac_fan_off_mode` (idempotent). Peers that are `unavailable`, unparsable, or not a JSON mapping count as not owning (failing toward reset rather than leaving a fan stuck on), only `h` is read (never `ho`), and peer helpers are never written.
- **Disabled peer mid-run (`hvac_peer_states`):** A peer instance that is disabled mid-run while its `h` still lists the thermostat keeps every other instance from resetting it, until that peer runs again or someone changes the `fan_mode`.
- **Shared HVAC join/stop race (`hvac_peer_states`):** A rare join/stop race fails toward resetting the fan; the joining instance then drops it.
- **Single per-run actuation timestamp (`a`):** `a` is one timestamp per run, so with a busy queue a later extend or another owned fan's `unavailable` → `on` recovery can advance `a` past a person's genuine `off` of an owned fan and cause that `off` to be ignored; if the person turns that fan back `on` within `~120 s` of the last actuation, stop turns it off.

## Troubleshooting

- **Fan or thermostat stayed on after scheduled or CO2 stop:** Check whether the exhaust fan was already `on` (or manually restarted more than `120 s` after `a`), whether the thermostat's `fan_mode` was already `hvac_fan_on_mode` (with no peer owner in `hvac_peer_states`) or in a third mode before the run started or changed externally, or whether another peer instance in `hvac_peer_states` still lists the thermostat in its `h` — unowned or still-peer-owned targets are intentionally kept on. Inspect `states('<run_state>')` (and peer helpers if configured) and the automation trace to see which entities were recorded in `f` / `o` / `h` / `ho`.
- **CO2 high did not start ventilation:** Verify at least one of `fans` or `hvac_fans` is configured, the current time matches the active profile's window (inside `window_start`–`window_end` for night, outside it when the day profile is on), `co2_enabled` is ON, `co2_sensor` is numeric and strictly above the active profile's on threshold for its hold duration, cooldown `n` has elapsed (`now >= n`, after which an idle room above the threshold is re-checked once by `cooldown_end`), no override/blocker/extra condition is blocking, and (with the day profile on) the trigger belongs to the active profile (raw `co2_high` counts only at night, `co2_high_day` only in the day).
- **Open-sensor trigger did not start ventilation:** Verify `open_sensors` has at least one sensor continuously `"on"` for `>= open_for` (or `"on"` at cold Home Assistant startup), `x` is `0` in `states('<run_state>')` (if a previous open run hit `open_max_run`, wait for `all_closed`), `automation_override` / `blocking_entities` / `extra_conditions` pass, and (if `open_co2_floor > 0`) `co2_sensor` meets `open_co2_floor` on fresh `opened` or `open_co2_floor + open_co2_floor_band` on automatic starts/restarts (or `unavailable`, which fails open).
- **Log warning `"has co2_enabled enabled with no co2_sensor"` or `"open_co2_floor ... with no co2_sensor"`:** Configure `co2_sensor`, or disable `co2_enabled` (`false`) / `open_co2_floor` (`0`) for sensorless runs.
- **Thermostat `hvac_fans` not turning on:** Confirm the thermostat's `fan_mode` equals `hvac_fan_off_mode` before the run and that `hvac_fan_on_mode` / `hvac_fan_off_mode` match the thermostat's exact `fan_modes` strings (for instance, `"on"`/`"auto"` vs `"On"`/`"Auto"`).
- **Run ended early:** Check Logbook / Traces for `fan_change` / `hvac_fan_change` (another automation or person changed the fan or `fan_mode`, so ownership was dropped without fighting) or `co2_low` after `min_run`.
- **Log warning `"failed to confirm"` or `"unresolved stop"`:** The target exhaust fan or thermostat did not confirm the requested state/mode after the initial send plus one re-send (`5 s` later), or was `unavailable` at stop. Check device connectivity; unresolved stop targets remain in pending-off (`o`) or pending-reset (`ho`) until recovery or seen off / `hvac_fan_off_mode`.
- **Log warning `"left on: changed outside this automation"`:** During stop or pending-off verify, the fan transitioned to `on` with an external context, so the automation dropped ownership and left it on rather than overriding a manual switch press (note that a brief device flap `unavailable` → `on` inside the `5 s` verify window looks the same to Home Assistant).
