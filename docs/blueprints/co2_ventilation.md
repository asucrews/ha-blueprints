# CO2 Ventilation

Implementation documentation for `co2_ventilation.yaml` (`v1.0.0`).

## Scope

Turns on one or more configured exhaust fans (`switch`, `fan`, or `light`) when room CO2 exceeds `co2_on_threshold` during a configurable sleep window, and on an optional daily scheduled flush. Tracks per-fan ownership in a dedicated `input_text` helper so it only ever turns off fans it turned on itself, surviving Home Assistant restarts and automation reloads.

- **Does:** Turn on available `off` fans on CO2 trigger or schedule, verify and retry once (`5 s` settle), persist ownership/deadlines/cooldown in `run_state` JSON, drop ownership immediately when another controller turns a fan off, stop cleanly on `run_end` / `co2_low` / `window_end`, log start/extend/stop to Logbook, and enforce `automation_override`, `blocking_entities`, and `extra_conditions` on starts without stranding active runs.
- **Does not:** Turn off fans that were already `on` when the run started, fight manual or humidity/occupancy turn-offs, read settings from dashboard helpers, or send push notifications in `v1.0.0`.

## Source

- Blueprint: `blueprints/automation/co2_ventilation/v1/co2_ventilation.yaml`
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
| `fans` | `entity` (`switch` / `fan` / `light`, multiple) | required | Exhaust fan entities to manage; only `off` available fans are owned. |
| `run_state` | `entity` (`input_text`) | required | Dedicated `input_text` (`max: 255`, no `initial:`) storing active run JSON. |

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

- **Mode:** `queued` (`max: 10`, `max_exceeded: silent`) so concurrent `fan_change`, boundary, and trigger events update the `run_state` JSON in order without clobbering each other.
- **Persistent state (`run_state`):** Compact JSON `{"f":[<owned fan ids>],"r":"co2"|"sched","s":<start ts>,"u":<end-by ts>,"n":<cooldown-until ts>}`. Empty or corrupt JSON is treated as idle, and an active record with missing or `<= 0` `u` is treated as expired. If `run_state` itself is `unavailable`, the automation logs a warning and stops without turning on any fans. Before any `homeassistant.turn_on`, projected JSON length is checked against `min(255, helper max)`: over-limit new starts turn nothing on and log a warning (`system_log.write`), and scheduled extends add only fans that fit (logging any skipped fans). After turning fans on, `input_text.set_value` is verified against the helper state; if the write failed, only the fans started by that run are turned back off and a warning is logged.
- **Triggers:**
  - `co2_high`: `numeric_state` of `co2_sensor` above `co2_on_threshold` for `co2_on_for` (enabled when `co2_enabled`).
  - `window_start`: `time` at `window_start` (starts a CO2 run if idle, CO2 is already above `co2_on_threshold`, and not in cooldown).
  - `schedule`: `time` at `schedule_time` (enabled when `schedule_enabled`; ignores sleep window and cooldown; extends active CO2 runs).
  - `co2_low`: `numeric_state` of `co2_sensor` below `co2_off_threshold` for `co2_off_for` (stops only `"co2"` runs after `min_run` when `co2_off_threshold < co2_on_threshold`).
  - `run_end`: `template` (`now() >= u` or `u <= 0` when `f` is non-empty, ~1-minute resolution; stops any active run).
  - `window_end`: `time` at `window_end` (stops active `"co2"` runs when `window_start != window_end`; never stops `"sched"` runs).
  - `fan_change`: `state` of `fans` (`not_to: [unavailable, unknown]`, ignoring attribute-only updates). Drops owned fans from `f` only when they transition to `off` externally (non-off transitions such as `off` → `on` or `unavailable` → `on` keep ownership); if the last owned fan is dropped, clears `f`, sets `n = now + cooldown`, and logs to Logbook. Own fan writes are dropped by the top-level condition matching `this.context.id`.
  - `override_off` and `blocker_released`: reconcile idle state like `window_start`.
  - `ha_start` (`homeassistant` `start` and `automation_reloaded`) and manual runs (`Run actions`): stop expired active runs (`now >= u` or missing/`<= 0` `u`), preserve live active runs, and reconcile idle state like `window_start`.
- **Fan commands & verify:** Uses `homeassistant.turn_on` / `homeassistant.turn_off` per entity with `continue_on_error: true`, waits up to `5 s` (early exit once all targets match), and re-sends once for any fan still not in target state. Fans that still fail to turn on are not recorded in `f` (and logged via `system_log.write`); fans that still fail to turn off are logged via `system_log.write` (`logger: blueprints.co2_ventilation`), while `f` is cleared and cooldown `n` is set.
- **Sensor unavailable:** `unavailable`/`unknown` `co2_sensor` blocks CO2 starts and `co2_low` stops; `run_end`, `window_end`, and `schedule` still operate normally.

## Controls Priority

1. **Automation Override (`automation_override` ON):** Blocks new starts and reconciles; active runs still finish normally and external `fan_change` still updates ownership. Reconciles on `on` → `off`.
2. **Blocking Entities (`blocking_entities`, any ON):** Blocks new starts and reconciles; active runs still finish normally. Reconciles when the last blocker turns `off`.
3. **Extra Conditions (`extra_conditions`):** Must pass before starting a run.

## Setup Order

1. Add the `input_text` helper (`max: 255`, no `initial:` so state survives restarts) to your configuration or packages and reload Input texts:

   ```yaml
   input_text:
     bedroom_co2_ventilation_state:
       name: Bedroom CO2 Ventilation State
       max: 255
       icon: mdi:fan-clock
   ```
2. Install `blueprints/automation/co2_ventilation/v1/co2_ventilation.yaml` (`min_version: 2026.12.1`).
3. Create an automation instance and bind `co2_sensor`, `fans`, and `run_state`.
4. Configure thresholds, sleep window, scheduled flush, and optional controls.
5. Trigger **Run actions** inside the sleep window to verify reconciliation in Traces and Logbook.

## Known Limits (v1.0.0)

- **`input_text` 255-character limit (fails safe):** Home Assistant `input_text` helpers are limited to `255` characters (or the helper's `max` attribute, whichever is smaller), which fits roughly `4` fan entity IDs depending on entity ID length. The blueprint checks projected JSON length before turning any fan on and fails safe: an over-limit new start turns nothing on and logs a `system_log.write` warning naming the automation, and a scheduled extend adds only fans that fit (logging any skipped fans). If `input_text.set_value` still fails after turning fans on, newly started fans are turned back off and a warning is logged.
- **`co2_low` arriving before `min_run`:** Because `co2_low` is a `numeric_state` trigger (`below: co2_off_threshold` for `co2_off_for`), if it arrives before `min_run` has elapsed it is ignored and does not re-fire while CO2 stays below `co2_off_threshold`, so that run lasts until `max_run` (`run_end`) or `window_end` (unless CO2 rises to or above `co2_off_threshold` and drops below it again).
- **Edge-triggered `co2_high` (`numeric_state`):** `co2_high` fires only when CO2 crosses from `<= co2_on_threshold` to `> co2_on_threshold`. After a run ends with CO2 still above `co2_on_threshold`, a new CO2 run waits for CO2 to drop to or below `co2_on_threshold` and cross above it again, even after `cooldown` expires (unless a boundary/reconcile trigger such as `window_start` or `override_off` fires).
- `run_end` uses a `now()` template trigger with ~1-minute resolution, so runs may finish up to ~1 minute after `end_by`.
- If `co2_off_threshold >= co2_on_threshold`, `co2_low` early stops are suppressed and `max_run` bounds the run.
- `co2_sensor` returning from `unavailable` above `co2_on_threshold` re-arms `numeric_state`; the active-run and cooldown checks prevent duplicate starts.
- If Home Assistant is down across `schedule_time`, `ha_start` does not retroactively start a missed scheduled flush.

## Troubleshooting

- **Fan stayed on after scheduled or CO2 stop:** Check whether the fan was already `on` before the run started — by design, unowned fans are never turned off. Inspect `states('<run_state>')` and the automation trace to see which fans were recorded in `f`.
- **CO2 high did not start a fan:** Verify the current time is inside `window_start`–`window_end`, `co2_enabled` is ON, `co2_sensor` is numeric and strictly above `co2_on_threshold` for `co2_on_for`, cooldown `n` has elapsed (`now >= n`), and no override/blocker/extra condition is blocking.
- **Run ended early:** Check Logbook / Traces for `fan_change` (another automation or manual switch turned the fan off, so ownership was dropped without fighting) or `co2_low` after `min_run`.
- **Log warning `"failed to turn on/off fan(s) after retry"`:** The target fan did not confirm the requested state after the initial send plus one re-send (`5 s` later). Check device connectivity.
