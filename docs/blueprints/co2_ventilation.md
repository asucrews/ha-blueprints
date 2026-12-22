# CO2 Ventilation

Implementation documentation for `co2_ventilation.yaml` (`v1.0.0`).

## Scope

Turns on one or more configured exhaust fans (`switch`, `fan`, or `light`) when room CO2 exceeds `co2_on_threshold` during a configurable sleep window, and on an optional daily scheduled flush. Tracks per-fan ownership in a dedicated `input_text` helper so it only ever turns off fans it turned on itself, surviving Home Assistant restarts and automation reloads.

- **Does:** Write and verify `run_state` before `turn_on`, turn on available `off` fans on CO2 trigger or schedule, verify and retry once (`5 s` settle) while never re-sending to or retaining ownership of fans reversed externally during verify, persist ownership/pending-off/actuation-anchor/deadlines/cooldown in `run_state` JSON, validate stored IDs against `fans`, drop ownership or update `a` on `unavailable` → `on` with verified writes (with a `120 s` actuation-window guard `a + 120 s` at stop), track unresolved stop targets in `o` until recovery/`off`, stop cleanly on `run_end` / `co2_low` / `window_end`, log start/extend/stop to Logbook, and enforce `automation_override`, `blocking_entities`, and `extra_conditions` on starts without stranding active runs.
- **Does not:** Turn off fans that were already `on` when the run started, fight manual or humidity/occupancy turn-offs, read settings from dashboard helpers, or send push notifications in `v1.0.0`.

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
- **Persistent state (`run_state`):** Compact JSON `{"f":[<owned fan ids>],"o":[<pending-off fan ids>],"r":"co2"|"sched","s":<start ts>,"a":<last actuation ts>,"u":<end-by ts>,"n":<cooldown-until ts>}` (`a` records the latest start, extend that turned fans on, owned-fan `unavailable` → `on` recovery, or `ha_start`/`automation_reloaded` refresh for active runs, falling back to `s` if missing/invalid). Empty or corrupt JSON is treated as idle, and an active record with missing or `<= 0` `u` is treated as expired. Every ID read from `f` or `o` is validated against the configured `fans` list; stale, foreign, or malformed entries are discarded with a `system_log.write` warning and never commanded. If `run_state` itself is `unavailable`, the automation logs a warning and stops without turning on any fans. Before writing or turning any fan on, projected JSON length (including `o` and `a`) is checked against `min(255, helper max)`: over-limit new starts turn nothing on and log a warning (`system_log.write`), and scheduled extends add only fans that fit (logging any skipped fans). Start/extend writes and verifies `input_text.set_value` (retrying once) BEFORE any `homeassistant.turn_on`: if the write still fails, nothing is turned on; every fan sent `turn_on` stays owned in `f` (confirmed or not), so late confirmations are still turned off at stop and unstarted fans are skipped.
- **Triggers:**
  - `co2_high`: `numeric_state` of `co2_sensor` above `co2_on_threshold` for `co2_on_for` (enabled when `co2_enabled`).
  - `window_start`: `time` at `window_start` (starts a CO2 run if idle, CO2 is already above `co2_on_threshold`, and not in cooldown).
  - `schedule`: `time` at `schedule_time` (enabled when `schedule_enabled`; ignores sleep window and cooldown; extends active CO2 runs).
  - `co2_low`: `numeric_state` of `co2_sensor` below `co2_off_threshold` for `co2_off_for` (stops only `"co2"` runs after `min_run` when `co2_off_threshold < co2_on_threshold`).
  - `run_end`: `template` (`now() >= u` or `u <= 0` when `f` is non-empty, ~1-minute resolution; stops any active run).
  - `window_end`: `time` at `window_end` (stops active `"co2"` runs when `window_start != window_end`; never stops `"sched"` runs).
  - `fan_change`: `state` of `fans` (`not_to: [unavailable, unknown]`, ignoring attribute-only updates). Drops owned fans from `f` only when they transition to `off` externally and are still `off` at run time with `to_state.last_changed` newer than `a` (fallback `s`; every write of `a` rounds up to the next whole second via `ceil`) (with verified/retried `input_text.set_value` writes and a `system_log.write` warning if retry fails), so stale queued `'off'` events from a preceding stop cannot drop re-owned or unconfirmed fans even later in the same second; if the last owned fan is dropped, clears `f`, sets `n = now + cooldown`, and logs to Logbook. When an owned fan in `f` recovers `unavailable`/`unknown` → `on`, updates `a` = `ceil(now)` with a verified/retried write so stop won't skip it. For pending-off fans in `o`, `unavailable`/`unknown` → `on` turns the fan off (moving it out of `o` on success, or keeping it in `o` with a warning on failure), while `off` (still `off` at run time and `to_state.last_changed > a`) or foreign-context `off` → `on` drops it from `o` without turning it off. Own fan writes are dropped by the top-level condition matching exact `trigger.to_state.context.id == this.context.id` (child contexts where `parent_id` matches ours count as foreign).
  - `override_off` and `blocker_released`: reconcile idle state like `window_start`.
  - `ha_start` (`homeassistant` `start` and `automation_reloaded`) and manual runs (`Run actions`): on `ha_start`/`automation_reloaded`, refresh `a = ceil(now)` with a verified/retried write and 255 pre-check whenever `f` is non-empty (expired or not) so HA state recreation does not trip the stop guard on either live runs or expiry stops; stop expired active runs (`now >= u` or missing/`<= 0` `u`), resolve pending-off fans in `o` (turning off `on` fans, removing `off` fans, keeping `unavailable`/failed fans with a warning), preserve live active runs, and reconcile idle state like `window_start`.
- **Fan commands, verify, & stop guard:** Records the command timestamp before calling `homeassistant.turn_on` / `homeassistant.turn_off` per entity with `continue_on_error: true`, waits up to `5 s` (early exit once all targets match), and re-sends once, re-checking each fan immediately before its own re-send. Across start, stop, and pending-off paths, any fan whose state changed after the command with a context other than this automation's exact context ID (reversed by a person or another automation, including child-context reactions where `parent_id` matches ours) is excluded from the re-send, remains sticky in the run's reversal set even if it later becomes `unavailable`, and is dropped from ownership (`f` via a verified write on start; omitted from `o` on stop/pending-off). Stop and pending-off reversals (fan left `on`) log a `system_log.write` warning (`left on: changed outside this automation ...`), while start reversals (fan left `off`) do not warn. Fans that fail to confirm `turn_on` without a foreign reversal stay owned in `f` with a warning logged. At stop, any owned fan whose current `on` state began more than `120 s` after the latest actuation `a` (`a` falls back to `s` when missing/invalid) with a foreign context (including child contexts) is skipped with a warning (never turning off a manual restart after a failed drop write). Owned fans that are `unavailable`/`unknown` at stop or remain `on` after verify + retry (without a foreign reversal) stay in `o` while `f` is cleared and cooldown `n` is set, and a `system_log.write` warning (`logger: blueprints.co2_ventilation`) reports actual post-retry states and explicitly lists fans still `on`.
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
3. Create an automation instance and bind `co2_sensor`, `fans`, and `run_state`.
4. Configure thresholds, sleep window, scheduled flush, and optional controls.
5. Trigger **Run actions** inside the sleep window to verify reconciliation in Traces and Logbook.

## Known Limits (v1.0.0)

- **`input_text` 255-character limit (fails safe):** Home Assistant `input_text` helpers are limited to `255` characters (or the helper's `max` attribute, whichever is smaller), which fits roughly `4` fan entity IDs depending on entity ID length (fewer when pending-off entries `o` are also present). The blueprint checks projected JSON length (including `o`) before writing or turning any fan on and fails safe: an over-limit new start turns nothing on and logs a `system_log.write` warning naming the automation, and a scheduled extend adds only fans that fit (logging any skipped fans). If `input_text.set_value` fails (and retry also fails) before start/extend, nothing is turned on and a warning is logged.
- **`120 s` actuation window guard:** Stop never turns off an owned fan whose current `on` state started more than `120 s` after the latest actuation `a` (start, scheduled extend that turns fans on, owned-fan `unavailable` → `on` recovery, or `ha_start`/`automation_reloaded` refresh for active runs; missing/invalid `a` falls back to `s`) unless that state's context matches this automation's context. This protects a manual restart after a failed drop write without stranding fans added by a later extend, recovering from `unavailable`, or surviving a restart/reload (where HA recreates state with a new `last_changed` and empty context); a foreign `off` → `on` within `120 s` of an actuation of that run still falls inside the guard window, and a confirmation arriving more than `120 s` after the last actuation `a` (with no restart) is skipped at stop with a `system_log.write` warning.
- **Pending-off (`o`) recovery:** Fans that are `unavailable` at stop (or fail stop verify + retry) remain in `o` until they report `unavailable`/`unknown` → `on`, are seen `off`, or `ha_start` / `automation_reloaded` / manual run executes; if a pending-off fan transitions `off` → `on` with a foreign context, it is treated as a manual start and dropped from `o`.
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

- **Fan stayed on after scheduled or CO2 stop:** Check whether the fan was already `on` before the run started or was manually restarted more than `120 s` after the latest actuation `a` — unowned fans and manual restarts after `a + 120 s` are never turned off. Inspect `states('<run_state>')` and the automation trace to see which fans were recorded in `f` or `o`.
- **CO2 high did not start a fan:** Verify the current time is inside `window_start`–`window_end`, `co2_enabled` is ON, `co2_sensor` is numeric and strictly above `co2_on_threshold` for `co2_on_for`, cooldown `n` has elapsed (`now >= n`), and no override/blocker/extra condition is blocking.
- **Run ended early:** Check Logbook / Traces for `fan_change` (another automation or manual switch turned the fan off, so ownership was dropped without fighting) or `co2_low` after `min_run`.
- **Log warning `"failed to confirm turn_on"` or `"unresolved stop for fan(s)"`:** The target fan did not confirm the requested state after the initial send plus one re-send (`5 s` later), or was `unavailable` at stop. Check device connectivity; unresolved stop targets remain in pending-off (`o`) until recovery or seen `off`.
- **Log warning `"left on: changed outside this automation"`:** During stop or pending-off verify, the fan transitioned to `on` with an external context, so the automation dropped ownership and left it on rather than overriding a manual switch press (note that a brief device flap `unavailable` → `on` inside the `5 s` verify window looks the same to Home Assistant).
