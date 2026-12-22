# CO2 Ventilation v1

Automation blueprint (`v1.0.0`, `min_version: 2026.12.1`) that turns on one or more exhaust fans when CO2 rises above a threshold during a sleep window, and optionally runs a daily scheduled ventilation flush, while only ever turning off fans it turned on itself.

## Files

- `co2_ventilation.yaml` — automation blueprint (`v1.0.0`).
- [`co2_ventilation_package_template.yaml`](./co2_ventilation_package_template.yaml) — companion `input_text` helper package template (`max: 255`, no `initial:`).
- `CHANGELOG_co2_ventilation.md` — version history.

## What the Blueprint Does

- **Ownership safety (core rule):** At run start, only configured `fans` currently `off` and available are targeted and recorded in `run_state`. Any fan already `on` (started manually or by another automation such as humidity or occupancy) is never recorded and never turned off by this automation. If an owned fan is turned off externally, `fan_change` drops it from `run_state` immediately without fighting (only when the fan is still `off` at run time and `to_state.last_changed` is newer than `a`, falling back to `s`, so stale queued `'off'` events cannot drop re-owned fans; drop writes are verified and retried once, logging a warning if the retry fails; non-off transitions in `f` keep ownership, and `unavailable`/`unknown` → `on` recovery of a fan in `f` updates `a` = `ceil(now)` with a verified/retried write). On `ha_start` and `automation_reloaded`, whenever `f` is non-empty (expired or not), `a` is refreshed to `ceil(now)` (verified/retried write with the 255-char pre-check) so Home Assistant recreating fan states at restart does not trip the stop guard (including when HA restarts after `u` has elapsed). As a belt-and-suspenders guard, stop never turns off a fan whose current `on` state started more than `120 s` after the latest actuation `a` (`a` falls back to `s` for older records) unless that state's context matches this automation's context.
- **Persistent run state (`run_state` `input_text`):** Stores compact JSON `{"f":[<owned fan ids>],"o":[<pending-off fan ids>],"r":"co2"|"sched","s":<start ts>,"a":<last actuation ts>,"u":<end-by ts>,"n":<cooldown-until ts>}` so active runs, pending-off fans, actuation anchor `a`, deadlines, and cooldowns survive Home Assistant restarts and automation reloads. Create the `input_text` with `max: 255` and no `initial:` value so Home Assistant restores it across restarts. Empty or invalid JSON is treated as idle, an active record with missing or `<= 0` `u` is treated as expired, and every stored ID in `f` and `o` is validated against the configured `fans` list (stale, foreign, or malformed entries are discarded with a `system_log.write` warning and never commanded). Before turning any fan on, the blueprint checks projected JSON length (including `o` and `a`) against `min(255, helper max)`: over-limit new starts turn nothing on and log a warning, and scheduled extends add only fans that fit (logging any skipped fans). Start/extend writes and verifies `run_state` (retrying once) BEFORE any `homeassistant.turn_on`: if the write still fails, nothing is turned on; every fan sent `turn_on` stays owned in `f` (confirmed or not) so late confirmations are still turned off at stop and unstarted fans are skipped.
- **Pending-off tracking (`o`):** At stop, any owned fan that is `unavailable`/`unknown` or remains `on` after stop verify + one re-send moves into `o` while the run ends (`f` cleared, `n` set), and a `system_log.write` warning reports unresolved fans with their actual post-retry states and explicitly lists fans still `on`. Pending-off fans are turned off when they next recover `unavailable`/`unknown` → `on` (`fan_change`) or on `ha_start` / `automation_reloaded` / manual run, and leave `o` when seen `off` or when turned `on` from `off` with a foreign context (person's choice).
- **CO2-triggered runs (`co2_high`, `window_start`, reconcile):** When `co2_enabled` is ON, the current time is inside `window_start`–`window_end` (`start > end` crosses midnight; `start == end` means all day), `co2_sensor` is numeric and above `co2_on_threshold` (held for `co2_on_for` on `co2_high`, or already above on `window_start` / `ha_start` / `override_off` / `blocker_released` / manual run), not in `cooldown`, and no run is active, turns on available off fans until `now + max_run`.
- **Scheduled flush (`schedule`):** When `schedule_enabled` is ON, triggers at `schedule_time` for `schedule_duration`, ignoring both the sleep window and `cooldown`. If a CO2 run is already active, extends `end_by` to `max(end_by, now + schedule_duration)`, switches reason to `"sched"`, and adds any newly turned-on fans that fit within `run_state`.
- **Stop paths:**
  - `run_end` (`now >= end_by` or missing/`<= 0` `end_by`, ~1-minute template trigger resolution): always stops the active run.
  - `co2_low` (`co2_sensor < co2_off_threshold` for `co2_off_for`): stops only `"co2"` runs and only after `min_run` has elapsed.
  - `window_end`: stops only `"co2"` runs (when `window_start != window_end`); scheduled runs always finish their full duration.
  - Stopping turns off owned fans still `on` (within `a + 120 s` or own context), moves unresolved fans to `o`, clears `f`, and writes `n = now + cooldown`.
- **Verify and one re-send:** Records the command timestamp before calling `homeassistant.turn_on` / `homeassistant.turn_off` per entity with `continue_on_error: true`, waits up to `5 s` (exiting early once all target fans match), and re-sends once, re-checking each fan immediately before its own re-send. Across start, stop, and pending-off paths, any fan whose state changed after the command with a context other than this automation's exact context ID (reversed by a person or another automation, including child contexts where `parent_id` matches ours) is excluded from the re-send, stays sticky in the run's reversal set even if it later becomes `unavailable`, and is dropped from ownership (`f` via a verified write on start, or omitted from `o` on stop/pending-off). On stop and pending-off paths, any fan dropped as a foreign reversal (left `on`) logs a `system_log.write` warning (`left on: changed outside this automation ...`); start-direction reversals (fan left `off`) do not warn. Fans that fail to confirm `turn_on` without a foreign reversal stay owned in `f` with a `system_log.write` warning, and unresolved stop/pending-off fans remain in `o` with actual post-retry states logged via `system_log.write` (`logger: blueprints.co2_ventilation`).
- **Logbook entries (`logbook.log`):** Writes an entry on start, extend, and stop naming the reason, current CO2 reading (or `unavailable`), and affected fans.
- **Concurrency & loop avoidance (`mode: queued`, `max: 10`, `max_exceeded: silent`):** Queuing serializes read-modify-write updates to `run_state` JSON. Own fan writes are dropped at the top-level condition of `fan_change` by exact context ID match (`trigger.to_state.context.id == this.context.id`), and `fan_change` `'off'` drops from `f`/`o` only when the fan's current runtime state is `off` and `to_state.last_changed` is newer than `a` (fallback `s`; every write of `a` rounds up to the next whole second via `ceil`), protecting re-owned and unconfirmed fans from stale queued `'off'` events even later in the same second.
- **Controls (priority order):**
  1. `automation_override` ON → blocks new starts and reconciles; active runs still finish normally (fans are never stranded on) and external `fan_change` events still drop ownership. Reconciles when turned OFF (`on` → `off`).
  2. `blocking_entities` (any ON) → blocks new starts and reconciles; active runs still finish normally. Reconciles when the last blocker turns OFF.
  3. `extra_conditions` → optional user conditions checked before starting.

## Standards Notes (`Should` omissions)

- **No helper overrides for thresholds, windows, or durations:** Settings intentionally live in the blueprint inputs (automation settings form) rather than dashboard helpers so each instance stays self-contained except for the single internal `run_state` `input_text`.
- **No `respect_others` boolean toggle:** Per-fan ownership tracking in `run_state` enforces strict non-interference directly (fans already `on` are never recorded or turned off, and externally changed fans are dropped immediately without needing a heuristic toggle).

## Known Limits (v1.0.0)

- **`input_text` 255-character limit (fails safe):** Home Assistant `input_text` helpers are limited to `255` characters (or the helper's `max` attribute, whichever is smaller), which holds roughly `4` fan entity IDs depending on entity ID length (fewer when pending-off entries `o` are also present). Before writing `run_state` or turning any fan on, the blueprint checks projected JSON length (including `o`) and fails safe: an over-limit new start turns nothing on and logs a `system_log.write` warning naming the automation; a scheduled extend adds only fans that fit (logging any skipped fans). If `input_text.set_value` fails (and retry also fails) before start/extend, nothing is turned on and a warning is logged.
- **`120 s` actuation window guard:** Stop never turns off an owned fan whose current `on` state started more than `120 s` after the latest actuation `a` (start, scheduled extend that turns fans on, owned-fan `unavailable` → `on` recovery, or `ha_start`/`automation_reloaded` refresh for active runs; missing/invalid `a` falls back to `s`) unless that state's context matches this automation's context. This protects a manual restart after a failed drop write without stranding fans added by a later extend, recovering from `unavailable`, or surviving a restart/reload (where HA recreates state with a new `last_changed` and empty context); a foreign `off` → `on` inside `120 s` of an actuation of that run still falls inside the guard window, and a confirmation arriving more than `120 s` after the last actuation `a` (with no restart) is skipped at stop with a `system_log.write` warning.
- **Pending-off (`o`) recovery:** Fans that are `unavailable` at stop (or fail stop verify + retry) stay in `o` until they report `unavailable`/`unknown` → `on`, are seen `off`, or `ha_start` / `automation_reloaded` / manual run executes; if a pending-off fan transitions `off` → `on` with a foreign context, it is treated as a manual start and dropped from `o`.
- **Device flap inside the verify window:** If a command is lost and the device goes `unavailable` then revives at its old state with a fresh context during the `5 s` verify wait, Home Assistant cannot distinguish that from a wall-switch press (device context without a `user_id`). On stop or pending-off recovery, the fan looks like a person's change, is dropped from ownership, and is left `on` with a `system_log.write` warning (`left on: changed outside this automation ...`); on start, it is dropped without a warning.
- **`co2_low` arriving before `min_run`:** `co2_low` (`numeric_state` below `co2_off_threshold` for `co2_off_for`) arriving before `min_run` has elapsed is ignored and does not re-fire while CO2 stays low, so that run lasts until `max_run` (`run_end`) or `window_end` (unless CO2 rises to or above `co2_off_threshold` and drops below it again).
- **Edge-triggered `co2_high` (`numeric_state`):** `co2_high` fires only on a crossing from `<= co2_on_threshold` to `> co2_on_threshold`. After a run ends with CO2 still above `co2_on_threshold`, a new CO2 run waits for CO2 to drop to or below `co2_on_threshold` and cross above it again, even after `cooldown` expires (unless a boundary/reconcile trigger such as `window_start` or `override_off` fires).
- **`run_end` ~1-minute resolution:** Uses a `now()` template trigger, so runs may end up to ~1 minute after `end_by`.
- **Thresholds & unavailable sensor:** If `co2_off_threshold >= co2_on_threshold`, `co2_low` early stops are suppressed and `max_run` bounds the run. While `co2_sensor` is `unavailable`/`unknown`, CO2 starts and `co2_low` stops are blocked (`run_end`, `window_end`, and scheduled runs still operate normally).
- **Missed schedule while Home Assistant is down:** If Home Assistant is offline across `schedule_time`, `ha_start` does not retroactively start a missed scheduled flush.
- **Sub-second external `off` after actuation:** Because every write of `a` rounds up to the next whole second (`ceil`), an external `off` occurring less than `1 s` after the automation's own actuation is treated as stale, so the fan stays recorded in `f` while `off` (harmless at stop because stop only turns off fans that are `on`).
- **Single per-run actuation timestamp (`a`):** `a` is one timestamp per run, so with a busy queue a later extend or another owned fan's `unavailable` → `on` recovery can advance `a` past a person's genuine `off` of an owned fan and cause that `off` to be ignored; if the person turns that fan back `on` within `~120 s` of the last actuation, stop turns it off.

## Required Helper

Template: [`co2_ventilation_package_template.yaml`](./co2_ventilation_package_template.yaml)

| Helper | Type | Max | Purpose |
|---|---|---|---|
| `run_state` | `input_text` | `255` | Stores active owned fans (`f`), pending-off fans (`o`), run reason (`r`), start (`s`), last actuation (`a`), deadline (`u`), and cooldown (`n`) as compact JSON. Omit `initial:` so state survives restarts. |

## Key Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `co2_sensor` | `entity` (`sensor`, `carbon_dioxide`) | required | CO2 sensor entity (ppm) |
| `fans` | `entity` (`switch` / `fan` / `light`, multiple) | required | Exhaust fan entities to manage |
| `run_state` | `entity` (`input_text`) | required | Persistent JSON state helper (max 255) |
| `co2_enabled` | `boolean` | `true` | Enable CO2-based runs |
| `co2_on_threshold` | `number` (`ppm`) | `1000` | Turn-on threshold |
| `co2_on_for` | `duration` | `00:10:00` | High-CO2 hold before starting |
| `co2_off_threshold` | `number` (`ppm`) | `800` | Early turn-off threshold (must be below `co2_on_threshold`) |
| `co2_off_for` | `duration` | `00:05:00` | Low-CO2 hold before early stop |
| `min_run` | `duration` | `00:10:00` | Minimum CO2 run before `co2_low` can stop |
| `max_run` | `duration` | `00:30:00` | Maximum CO2 run duration |
| `window_start` | `time` | `"22:00:00"` | Sleep window start (`== window_end` means all day) |
| `window_end` | `time` | `"07:00:00"` | Sleep window end |
| `schedule_enabled` | `boolean` | `true` | Enable daily scheduled run |
| `schedule_time` | `time` | `"03:00:00"` | Scheduled run start time |
| `schedule_duration` | `duration` | `00:30:00` | Scheduled run duration |
| `cooldown` | `duration` | `00:30:00` | Wait after run ends before CO2 may start again |
| `automation_override` | `entity` (`input_boolean`) | `[]` | Optional override blocking new starts |
| `blocking_entities` | `entity` (`input_boolean` / `binary_sensor`, multiple) | `[]` | Optional blockers holding new starts |
| `extra_conditions` | `condition` | `[]` | Optional extra conditions before starting |

## Setup

1. Create an `input_text` helper with `max: 255` and no `initial:` value using [`co2_ventilation_package_template.yaml`](./co2_ventilation_package_template.yaml) (replacing `room_slug` / `Room Friendly Name`) or see `examples/co2_ventilation/README.md`.
2. Install `blueprints/automation/co2_ventilation/v1/co2_ventilation.yaml` (`min_version: 2026.12.1`).
3. Create an automation instance selecting `co2_sensor`, `fans`, and `run_state`.
4. Adjust thresholds, sleep window, scheduled flush, and optional controls (`automation_override`, `blocking_entities`, `extra_conditions`).
5. Test with **Run actions** inside the sleep window (reconciles CO2 if above threshold; no-op outside the window) and check the automation trace and Logbook.
