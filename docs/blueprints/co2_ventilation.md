# CO2 Ventilation

Implementation documentation for `co2_ventilation.yaml` (`v1.1.0`).

## Scope

Turns on one or more configured exhaust fans (`switch`, `fan`, or `light`) and/or thermostat HVAC fans (`climate` via `climate.set_fan_mode`) when room CO2 exceeds `co2_on_threshold` during a configurable sleep window, and on an optional daily scheduled flush. Tracks per-device ownership in a dedicated `input_text` helper so it only ever turns off exhaust fans or resets thermostat fan modes it started itself, surviving Home Assistant restarts and automation reloads.

- **Does:** Write and verify `run_state` before commanding targets, turn on available `off` exhaust fans and set available `hvac_fan_off_mode` thermostats to `hvac_fan_on_mode` on CO2 trigger or schedule, verify and retry once (`5 s` settle) while never re-sending to or retaining ownership of exhaust fans reversed externally or thermostats moved to a third `fan_mode`, persist ownership (`f`/`h`), pending-off/reset (`o`/`ho`), actuation anchor `a`, deadlines, and cooldown in `run_state` JSON, validate stored IDs against `fans` and `hvac_fans`, drop ownership on external changes, track unresolved stop targets in `o` / `ho` until recovery/`off`/`off_mode`, stop cleanly on `run_end` / `co2_low` / `window_end`, log start/extend/stop to Logbook, and enforce `automation_override`, `blocking_entities`, and `extra_conditions` on starts without stranding active runs.
- **Does not:** Turn off exhaust fans already `on` or thermostats not at `hvac_fan_off_mode` when the run starts, modify thermostat `hvac_mode` or temperature set points, fight manual/external turn-offs or third-mode fan changes, read settings from dashboard helpers, or send push notifications in `v1.1.0`.

## Source

- Blueprint: `blueprints/automation/co2_ventilation/v1/co2_ventilation.yaml`
- Package template: [`blueprints/automation/co2_ventilation/v1/co2_ventilation_package_template.yaml`](../../blueprints/automation/co2_ventilation/v1/co2_ventilation_package_template.yaml)
- Family README: `blueprints/automation/co2_ventilation/README.md`
- Version README: `blueprints/automation/co2_ventilation/v1/README_co2_ventilation_v1.md`
- Changelog: `blueprints/automation/co2_ventilation/v1/CHANGELOG_co2_ventilation.md`
- Runtime test: `tests/co2_ventilation_runtime.py`
- Example: `examples/co2_ventilation/example_co2_ventilation_automation.yaml`

## Min HA Version

`2026.12.1`.

## Inputs

### Sensor, Fans & State

| Input | Type | Default | Purpose |
|---|---|---|---|
| `co2_sensor` | `entity` (`sensor`, `carbon_dioxide`) | required | CO2 sensor entity (ppm) for triggers and Logbook messages. |
| `fans` | `entity` (`switch` / `fan` / `light`, multiple) | `[]` | Optional exhaust fan entities to manage; only `off` available fans are owned. |
| `run_state` | `entity` (`input_text`) | required | Dedicated `input_text` (`max: 255`, no `initial:`) storing active run JSON. |

### HVAC fan (optional, collapsed)

| Input | Type | Default | Purpose |
|---|---|---|---|
| `hvac_fans` | `entity` (`climate`, multiple) | `[]` | Optional thermostat entities to manage via `climate.set_fan_mode`; only thermostats at `hvac_fan_off_mode` are owned. Configure `fans`, `hvac_fans`, or both (if both are empty, every trigger logs one warning and no-ops). |
| `hvac_fan_on_mode` | `text` | `"on"` | `fan_mode` value set while ventilating (must match the thermostat's `fan_modes` list). |
| `hvac_fan_off_mode` | `text` | `"auto"` | `fan_mode` expected before starting and restored at stop (must match the thermostat's `fan_modes` list). |

### CO2 Trigger

| Input | Type | Default | Purpose |
|---|---|---|---|
| `co2_enabled` | `boolean` | `true` | Enables CO2-based runs (`co2_high`, `window_start`, `co2_low`). |
| `co2_on_threshold` | `number` (`400–5000`, `ppm`) | `1000` | Start CO2 ventilation when CO2 rises above this threshold. |
| `co2_on_for` | `duration` | `00:10:00` | How long CO2 must stay above `co2_on_threshold` before `co2_high` fires. |
| `co2_off_threshold` | `number` (`300–4999`, `ppm`) | `800` | Stop CO2 run early when CO2 falls below this value (must be below `co2_on_threshold`). |
| `co2_off_for` | `duration` | `00:05:00` | How long CO2 must stay below `co2_off_threshold` before `co2_low` fires. |
| `min_run` | `duration` | `00:10:00` | Minimum CO2 runtime before `co2_low` may stop it early. |
| `max_run` | `duration` | `00:30:00` | Maximum duration for a CO2-started run. |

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
- **Persistent state (`run_state`):** Compact JSON `{"f":[<owned fan ids>],"o":[<pending-off fan ids>],"h":[<owned climate ids>],"ho":[<pending-reset climate ids>],"r":"co2"|"sched","s":<start ts>,"a":<last actuation ts>,"u":<end-by ts>,"n":<cooldown-until ts>}` (`h` and `ho` are omitted when `hvac_fans` is empty and no `h`/`ho` values exist, keeping `v1.0.0` exhaust-fan JSON byte lengths identical; `a` records the latest exhaust-fan actuation or `ha_start`/`automation_reloaded` refresh for `f`, falling back to `s`). Empty or corrupt JSON is treated as idle, and an active record (`f` or `h` non-empty) with missing or `<= 0` `u` is treated as expired. Stored IDs are validated against `fans` (`f`/`o`) and `hvac_fans` (`h`/`ho`); stale, foreign, or malformed entries are discarded with a `system_log.write` warning and never commanded. If both `fans` and `hvac_fans` are empty, every trigger logs one `system_log.write` warning and exits cleanly. If `run_state` itself is `unavailable`, the automation logs a warning and stops without commanding any device. Before writing or actuating targets, projected JSON length (including `o`, `ho`, and `a`) is checked against `min(255, helper max)`: over-limit new starts command nothing and log a warning (`system_log.write`), and scheduled extends add only targets that fit (logging skipped targets). Start/extend writes and verifies `input_text.set_value` (retrying once) BEFORE any `homeassistant.turn_on` or `climate.set_fan_mode`: if the write still fails, nothing is actuated; every target commanded stays owned in `f`/`h` (confirmed or not, unless reversed/changed externally during verify), so late confirmations are still turned off or reset at stop.
- **Triggers:**
  - `co2_high`: `numeric_state` of `co2_sensor` above `co2_on_threshold` for `co2_on_for` (enabled when `co2_enabled`).
  - `window_start`: `time` at `window_start` (starts a CO2 run if idle, CO2 is already above `co2_on_threshold`, and not in cooldown).
  - `schedule`: `time` at `schedule_time` (enabled when `schedule_enabled`; ignores sleep window and cooldown; extends active CO2 runs).
  - `co2_low`: `numeric_state` of `co2_sensor` below `co2_off_threshold` for `co2_off_for` (stops only `"co2"` runs after `min_run` when `co2_off_threshold < co2_on_threshold`).
  - `run_end`: `template` (`now() >= u` or `u <= 0` when `f` or `h` is non-empty, ~1-minute resolution; stops any active run).
  - `window_end`: `time` at `window_end` (stops active `"co2"` runs when `window_start != window_end`; never stops `"sched"` runs).
  - `fan_change`: `state` of `fans` (`not_to: [unavailable, unknown]`, ignoring attribute-only updates). Drops owned fans from `f` only when they transition to `off` externally and are still `off` at run time with `to_state.last_changed` newer than `a` (fallback `s`; every write of `a` rounds up to the next whole second via `ceil`) (with verified/retried `input_text.set_value` writes and a `system_log.write` warning if retry fails), so stale queued `'off'` events from a preceding stop cannot drop re-owned or unconfirmed fans even later in the same second; if the last owned target across `f` and `h` is dropped, ends the run, sets `n = now + cooldown`, and logs to Logbook. When an owned fan in `f` recovers `unavailable`/`unknown` → `on`, updates `a` = `ceil(now)` with a verified/retried write so stop won't skip it. For pending-off fans in `o`, `unavailable`/`unknown` → `on` turns the fan off (moving it out of `o` on success, or keeping it in `o` with a warning on failure), while `off` (still `off` at run time and `to_state.last_changed > a`) or foreign-context `off` → `on` drops it from `o` without turning it off. Own fan writes are dropped by the top-level condition matching exact `trigger.to_state.context.id == this.context.id` (child contexts where `parent_id` matches ours count as foreign).
  - `hvac_fan_change`: `state` of `hvac_fans` (`attribute: fan_mode`). Uses `fan_mode` value comparison at execution time rather than context IDs or trigger `to_state` payloads (ignoring `unavailable`/`unknown` or missing `fan_mode` updates so transient disconnects never drop ownership). For an owned thermostat in `h`, any current `fan_mode` other than `hvac_fan_on_mode` drops it from `h` without fighting (verified/retried write; ending the run with cooldown `n` and Logbook entry if both `f` and `h` become empty). For a pending-reset thermostat in `ho`, current `fan_mode == hvac_fan_on_mode` triggers a reset to `hvac_fan_off_mode` (`5 s` verify + retry; staying `on_mode` or becoming `unavailable` keeps it in `ho` with a warning), while `hvac_fan_off_mode` or any third mode clears it from `ho` without overriding.
  - `override_off` and `blocker_released`: reconcile idle state like `window_start`.
  - `ha_start` (`homeassistant` `start` and `automation_reloaded`) and manual runs (`Run actions`): on `ha_start`/`automation_reloaded`, refresh `a = ceil(now)` with a verified/retried write and 255 pre-check whenever `f` is non-empty (expired or not; skipped when only `h` is active) so HA state recreation does not trip the `fans` stop guard on either live runs or expiry stops; stop expired active runs (`now >= u` or missing/`<= 0` `u`), resolve pending-off fans in `o` and pending-reset thermostats in `ho`, preserve live active runs, and reconcile idle state like `window_start`.
- **Fan/thermostat commands, verify, & stop guard:** Records the command timestamp before calling `homeassistant.turn_on` / `homeassistant.turn_off` / `climate.set_fan_mode` per entity with `continue_on_error: true`, waits up to `5 s` (early exit once all targets match), and re-sends once, re-checking each target immediately before its own re-send.
  - **Exhaust fans (`fans`):** Across start, stop, and pending-off paths, any fan whose state changed after the command with a foreign context (including child contexts where `parent_id` matches ours) is excluded from the re-send, stays sticky in the run's reversal set even if it later becomes `unavailable`, and is dropped from ownership (`f` via a verified write on start; omitted from `o` on stop/pending-off). Stop and pending-off reversals (fan left `on`) warn; start reversals (fan left `off`) do not. At stop, any owned fan whose current `on` state began more than `120 s` after `a` with a foreign context is skipped with a warning.
  - **Thermostats (`hvac_fans`):** Ownership is `fan_mode` value-based without a `120 s` window; `hvac_mode` and temperature set points are never touched. Any thermostat moving to a third mode (neither `hvac_fan_on_mode` nor `hvac_fan_off_mode`) during start, stop, or pending-reset verify is excluded from re-send and dropped from ownership (`h` or `ho`) without overriding. Thermostats that are `unavailable` or fail to confirm `hvac_fan_on_mode` at start (without third-mode reversal) stay owned in `h` with a warning; thermostats that are `unavailable`/missing `fan_mode` or remain at `hvac_fan_on_mode` after stop/pending-reset retry move/stay in `ho` while `h` clears and `n` is set, logging unresolved targets and their states via `system_log.write` (`logger: blueprints.co2_ventilation`).
- **Sensor unavailable:** `unavailable`/`unknown` `co2_sensor` blocks CO2 starts and `co2_low` stops; `run_end`, `window_end`, and `schedule` still operate normally.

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
3. Create an automation instance and bind `co2_sensor`, `fans` and/or `hvac_fans` (matching your thermostat's exact `fan_modes` strings if using HVAC fans), and `run_state`.
4. Configure thresholds, sleep window, scheduled flush, and optional controls.
5. Trigger **Run actions** inside the sleep window to verify reconciliation in Traces and Logbook.

## Known Limits (v1.1.0)

- **`input_text` 255-character limit (fails safe):** Home Assistant `input_text` helpers are limited to `255` characters (or the helper's `max` attribute, whichever is smaller), which fits roughly `4` fan/thermostat entity IDs depending on entity ID length (fewer when pending entries `o`/`ho` are also present). The blueprint checks projected JSON length (including `o`, `ho`, and `a`) before writing or commanding any device and fails safe: an over-limit new start commands nothing and logs a `system_log.write` warning naming the automation, and a scheduled extend adds only targets that fit (logging any skipped targets). If `input_text.set_value` fails (and retry also fails) before start/extend, nothing is actuated and a warning is logged.
- **`120 s` actuation window guard (`fans` only):** Stop never turns off an owned exhaust fan in `f` whose current `on` state started more than `120 s` after the latest actuation `a` (start, scheduled extend that turns fans on, owned-fan `unavailable` → `on` recovery, or `ha_start`/`automation_reloaded` refresh when `f` is non-empty; missing/invalid `a` falls back to `s`) unless that state's context matches this automation's context. This protects a manual restart after a failed drop write without stranding fans added by a later extend, recovering from `unavailable`, or surviving a restart/reload (where HA recreates state with a new `last_changed` and empty context); a foreign `off` → `on` within `120 s` of an actuation of that run still falls inside the guard window, and a confirmation arriving more than `120 s` after the last actuation `a` (with no restart) is skipped at stop with a `system_log.write` warning. Thermostat ownership (`h`) uses `fan_mode` value comparison instead of context/`a` windows and has no `120 s` guard.
- **Thermostat manual override inside the `5 s` start verify window:** A person who sets a thermostat's `fan_mode` to `hvac_fan_off_mode` and back to `hvac_fan_on_mode` (or leaves it at `hvac_fan_off_mode`, indistinguishable from a lost command) within the `5 s` start verify window is not detected: the re-send leaves `fan_mode` at `hvac_fan_on_mode`, ownership remains in `h`, and the thermostat is reset to `hvac_fan_off_mode` at run end.
- **Thermostat manual start while pending reset (`ho`):** A person setting `hvac_fan_on_mode` manually while a thermostat is pending reset in `ho` (after it was `unavailable` or unconfirmed at run end, before recovery clears `ho`) is treated as the unresolved run returning and resets `fan_mode` to `hvac_fan_off_mode`.
- **Pending-off (`o`) & pending-reset (`ho`) recovery:** Fans in `o` remain pending until they report `unavailable`/`unknown` → `on`, are seen `off`, or `ha_start` / `automation_reloaded` / manual run executes (a foreign `off` → `on` drops from `o`). Thermostats in `ho` remain pending until seen at `hvac_fan_on_mode` (reset to `hvac_fan_off_mode`), `hvac_fan_off_mode` (cleared), or a third mode (cleared without overriding).
- **Device flap inside the verify window:** If a command is lost and the device goes `unavailable` then revives at its old state with a fresh context during the `5 s` verify wait, Home Assistant cannot distinguish that from a wall-switch press (device context without a `user_id`). On stop or pending-off recovery, the fan looks like a person's change, is dropped from ownership, and is left `on` with a `system_log.write` warning (`left on: changed outside this automation ...`); on start, it is dropped without a warning.
- **`co2_low` arriving before `min_run`:** Because `co2_low` is a `numeric_state` trigger (`below: co2_off_threshold` for `co2_off_for`), if it arrives before `min_run` has elapsed it is ignored and does not re-fire while CO2 stays below `co2_off_threshold`, so that run lasts until `max_run` (`run_end`) or `window_end` (unless CO2 rises to or above `co2_off_threshold` and drops below it again).
- **Edge-triggered `co2_high` (`numeric_state`):** `co2_high` fires only when CO2 crosses from `<= co2_on_threshold` to `> co2_on_threshold`. After a run ends with CO2 still above `co2_on_threshold`, a new CO2 run waits for CO2 to drop to or below `co2_on_threshold` and cross above it again, even after `cooldown` expires (unless a boundary/reconcile trigger such as `window_start` or `override_off` fires).
- `run_end` uses a `now()` template trigger with ~1-minute resolution, so runs may finish up to ~1 minute after `end_by`.
- If `co2_off_threshold >= co2_on_threshold`, `co2_low` early stops are suppressed and `max_run` bounds the run.
- `co2_sensor` returning from `unavailable` above `co2_on_threshold` re-arms `numeric_state`; the active-run and cooldown checks prevent duplicate starts.
- If Home Assistant is down across `schedule_time`, `ha_start` does not retroactively start a missed scheduled flush.
- **Sub-second external `off` after actuation:** Because every write of `a` rounds up to the next whole second (`ceil`), an external `off` occurring less than `1 s` after the automation's own actuation is treated as stale, so the fan remains recorded in `f` while `off` (harmless at stop because stop only turns off fans that are `on`).
- **Single per-run actuation timestamp (`a`):** `a` is one timestamp per run, so with a busy queue a later extend or another owned fan's `unavailable` → `on` recovery can advance `a` past a person's genuine `off` of an owned fan and cause that `off` to be ignored; if the person turns that fan back `on` within `~120 s` of the last actuation, stop turns it off.

## Troubleshooting

- **Fan or thermostat stayed on after scheduled or CO2 stop:** Check whether the exhaust fan was already `on` (or manually restarted more than `120 s` after `a`) or the thermostat's `fan_mode` was already `hvac_fan_on_mode` / in a third mode before the run started or changed externally — unowned targets are never turned off or reset. Inspect `states('<run_state>')` and the automation trace to see which entities were recorded in `f` / `o` / `h` / `ho`.
- **CO2 high did not start ventilation:** Verify at least one of `fans` or `hvac_fans` is configured, the current time is inside `window_start`–`window_end`, `co2_enabled` is ON, `co2_sensor` is numeric and strictly above `co2_on_threshold` for `co2_on_for`, cooldown `n` has elapsed (`now >= n`), and no override/blocker/extra condition is blocking.
- **Thermostat `hvac_fans` not turning on:** Confirm the thermostat's `fan_mode` equals `hvac_fan_off_mode` before the run and that `hvac_fan_on_mode` / `hvac_fan_off_mode` match the thermostat's exact `fan_modes` strings (for instance, `"on"`/`"auto"` vs `"On"`/`"Auto"`).
- **Run ended early:** Check Logbook / Traces for `fan_change` / `hvac_fan_change` (another automation or person changed the fan or `fan_mode`, so ownership was dropped without fighting) or `co2_low` after `min_run`.
- **Log warning `"failed to confirm"` or `"unresolved stop"`:** The target exhaust fan or thermostat did not confirm the requested state/mode after the initial send plus one re-send (`5 s` later), or was `unavailable` at stop. Check device connectivity; unresolved stop targets remain in pending-off (`o`) or pending-reset (`ho`) until recovery or seen off / `hvac_fan_off_mode`.
- **Log warning `"left on: changed outside this automation"`:** During stop or pending-off verify, the fan transitioned to `on` with an external context, so the automation dropped ownership and left it on rather than overriding a manual switch press (note that a brief device flap `unavailable` → `on` inside the `5 s` verify window looks the same to Home Assistant).
