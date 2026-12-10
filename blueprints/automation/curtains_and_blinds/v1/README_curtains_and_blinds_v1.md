# Curtains & Blinds v1

Automation blueprint (`v1.0.1`) for scheduled morning opening (weekday/weekend)
and sun-elevation evening closing of position-based curtains and optional
tilt-only blinds, with per-group retries that stop early once done,
close-only restart/reload/gating-release recovery, availability guards, and
optional override/blocker/condition/open-only gating. No helper entities or
companion package template are required.

## Files

- `curtains_and_blinds.yaml` — automation blueprint (`v1.0.1`).
- `CHANGELOG_curtains_and_blinds.md` — version history.

## What the Blueprint Does

- **Triggers (`mode: queued`, `max: 10`, `max_exceeded: silent`):**
  1. `weekday_open`: time trigger at `weekday_open_time`; acts when `workday_sensor` is `"on"`.
  2. `weekend_open`: time trigger at `weekend_open_time`; acts when `workday_sensor` is `"off"`.
  3. `evening_close`: `numeric_state` trigger on `sun.sun` `elevation` crossing `below: close_sun_elevation` (default `-0.833`); acts when `sun.sun` is available and `rising` is `false`.
  4. `ha_start`: Home Assistant `start` event to run close-only recovery when `sun.sun` is below `close_sun_elevation` and either `rising` is `false` or current local time is before the earlier of `weekday_open_time` and `weekend_open_time`.
  5. `reloaded`: `automation_reloaded` event to run close-only recovery under the same window guard.
  6. `override_off` / `blocker_off`: state triggers (`to: "off"`, enabled only when configured) to run close-only recovery when gating clears (including transitions from `"on"`, `"unavailable"`, `"unknown"`, or the first report of `"off"` after the listener attaches; never opens covers).
- **Controls (priority order):**
  1. `automation_override` ON, unavailable, or unknown → skips all actions; when it transitions to `"off"` (including from `"unavailable"` or `"unknown"`), runs close-only recovery.
  2. `blocking_entities` (any ON, unavailable, or unknown) → skips all actions; when the last one transitions to `"off"` (including from `"unavailable"` or `"unknown"`), runs close-only recovery.
  3. `extra_conditions` → evaluated once in `actions:` before acting (and re-checked before each retry).
  4. `open_conditions` → evaluated only on morning open paths (`weekday_open`, `weekend_open`, and before each open retry); never blocks `evening_close` or recovery.
  Override and blocking entities fail closed on `"on"`, `"unavailable"`, `"unknown"`, or missing state (evaluated via positive-match native `condition: state` with `match: any` and `state: ["on", unknown, unavailable]` inside `not` in both `conditions:` and `actions:`, which also passes `[]` defaults and supports valid entity registry UUIDs; a deleted or unresolvable registry UUID fails automation validation at load/reload).
- **Actions (`choose` on guarded `trigger_id`):**
  - On `weekday_open` / `weekend_open`: verifies `workday_sensor` natively (`"on"` for weekday, `"off"` for weekend; unavailable/unknown/missing fails closed) and evaluates `open_conditions`. Checks `curtains` and optional `blinds` independently using native `condition: state`: skips any group containing `"unavailable"`, `"unknown"`, or missing entities (recording the skip in the trace at that group's check) without waiting, if any cover in a healthy group is `"closing"` waits up to `2` minutes for the group to reach a resting state and rechecks availability, override/blockers, `extra_conditions`, `workday_sensor`, and `open_conditions` (skipping the group if still closing after `2` minutes), opens `curtains` (`cover.open_cover`) if any curtain is `"closed"`, and tilts `blinds` (`cover.set_cover_tilt_position` to `blind_open_tilt`, default `50`) if any blind is `"closed"`.
  - On `evening_close`, `ha_start`, `reloaded`, `override_off`, `blocker_off`, or `manual` (UI Run): evaluates `sun.sun` (and `now()` for recovery) directly inside the action sequence after leaving the queue (and again before closing after any moving wait) — `evening_close` checks `has_value('sun.sun')`, `elevation < close_sun_elevation`, and `rising is sameas false`, while recovery paths (`ha_start`, `reloaded`, `override_off`, `blocker_off`, `manual`) check `elevation < close_sun_elevation` and either `rising is sameas false` or current local time is before the earlier of `weekday_open_time` and `weekend_open_time`, so a queued recovery spanning the morning open cutoff sends nothing. When satisfied, checks `curtains` and `blinds` independently in parallel branches: skips any unavailable/unknown/missing group (recording the skip in the trace) without waiting, if any cover in a healthy group is `"opening"` waits up to `2` minutes for the group to reach a resting state and rechecks availability, override/blockers, `extra_conditions`, and the sun/time window (skipping the group if still opening after `2` minutes), closes `curtains` (`cover.close_cover`) if any curtain is `"open"`, and tilts `blinds` (`cover.set_cover_tilt_position` to `blind_close_tilt`, default `100`) if any blind is `"open"`, independently of curtains. Recovery paths (`ha_start`, `reloaded`, `override_off`, `blocker_off`, `manual`) send close once with no retry loop and exit immediately so they never hold the queue across a retry wait or past a scheduled open, and a scheduled open queued behind a close or recovery run executes right after it (up to `10` total runs — `1` active plus `9` queued — are kept; a full queue still drops extra triggers silently, and a scheduled open can wait behind the evening retry window of default `15` min first-to-last attempt plus service-call time). Never opens covers on recovery or manual runs.
  - **Retries:** Apply only to scheduled `weekday_open`, `weekend_open`, and `evening_close` triggers (never to recovery paths). `retry_count` (default `3`, minimum `1`) counts total send attempts including the initial send (default `3` sends at `0`, `7.5`, and `15` min). `curtains` and `blinds` execute in independent `parallel:` branches: any group skipped (unavailable, unknown, or missing) or already at target on the first send of a run is excluded from that run's retry checks and sends. Each group that received an initial send and has `retry_count > 1` waits up to `retry_interval` (default `00:07:30`, floored to a minimum of `1` minute / `60` seconds) using `wait_for_trigger` on that group's target/`unavailable`/`unknown` transitions and control active/offline transitions (`"on"`, `unknown`, `unavailable`), capping cover-state wakeups at `20` per window and waiting out any remaining time until the deadline while still watching override/blockers. That group's branch stops early as soon as its covers leave `"closed"` (open) or `"open"` (close), or if override/blockers become active or offline, without waiting for or disturbing its sibling. On timeout, re-checks controls (and `open_conditions` when opening) and fresh group availability before re-sending to that group if it still needs action. A group skipped at startup stays as-is until the next qualifying trigger.

## Key Inputs

| Input Group | Input | Type | Default | Purpose |
|---|---|---|---|---|
| `covers` | `curtains` | `entity` (`cover`, multiple) | required | Position-based curtain entities (`open_cover` / `close_cover`) |
| `covers` | `blinds` | `entity` (`cover`, multiple) | `[]` | Optional tilt-only blind entities (`set_cover_tilt_position`) |
| `morning_open` | `workday_sensor` | `entity` (`binary_sensor`) | required | `"on"` selects `weekday_open_time`; `"off"` selects `weekend_open_time` |
| `morning_open` | `weekday_open_time` | `time` | required | Morning open time when `workday_sensor` is `"on"` |
| `morning_open` | `weekend_open_time` | `time` | required | Morning open time when `workday_sensor` is `"off"` |
| `morning_open` | `blind_open_tilt` | `number` (`0`–`100` %) | `50` | Tilt position sent to `blinds` when opening |
| `evening_close` | `close_sun_elevation` | `number` (`-25`–`25` °) | `-0.833` | Sun elevation threshold below which covers close while setting |
| `evening_close` | `blind_close_tilt` | `number` (`0`–`100` %) | `100` | Tilt position sent to `blinds` when closing |
| `retries` | `retry_count` | `number` (`1`–`10`) | `3` | Maximum total send attempts including initial send (`1` disables retries; floored to `1`) |
| `retries` | `retry_interval` | `duration` | `00:07:30` | Wait window between attempts (floored to minimum `1` minute / `60` s) |
| `controls` | `automation_override` | `entity` (`input_boolean`) | `[]` | When ON, unavailable, unknown, or missing, skips all actions (fail closed) |
| `controls` | `blocking_entities` | `entity` (`input_boolean` / `binary_sensor`, multiple) | `[]` | When any is ON, unavailable, unknown, or missing, skips all actions (fail closed) |
| `controls` | `extra_conditions` | `condition` | `[]` | Additional conditions evaluated before acting and before each retry |
| `controls` | `open_conditions` | `condition` | `[]` | Additional conditions checked only for morning opening (and open retries) |

## Setup

1. Ensure you have a workday `binary_sensor` (such as the Home Assistant Workday integration) if you want separate weekday and weekend open times (if you use one schedule all week, point `workday_sensor` to a helper or set both times identically).
2. Create an automation from `Curtains & Blinds (1.0.1)` in the Home Assistant UI (or YAML).
3. Select `curtains` (and optional `blinds`), `workday_sensor`, `weekday_open_time`, and `weekend_open_time`.
4. Optionally adjust `blind_open_tilt`, `close_sun_elevation`, `blind_close_tilt`, **Retries (optional)** (`retry_count`, `retry_interval`), and **Controls & Gating (optional)** (`automation_override`, `blocking_entities`, `extra_conditions`, `open_conditions`).

## Standards Notes

- **"Respect other automations" (`STANDARDS.md` §3):** Not applied. Scheduled morning opening and evening closing are the blueprint's explicit purpose, and cover states change from manual or external triggers that the schedule intentionally overrides.
- **Group-level checks and mixed-group re-send (`STANDARDS.md` §6):** `curtains` and `blinds` are each checked at the group level using native `condition: state` (`match: any`) so registry UUIDs work cleanly without template state reads. If any cover in a healthy group is still `"closed"` (open) or `"open"` (close), commands and retries are sent to that whole group, which re-sends to covers in a mixed group that already reached the target state.
- **Companion package template (`STANDARDS.md` §7):** None needed; this blueprint does not require any helper entities.
- **Minimum Home Assistant version (`2026.12.1`):** The release the author runs and tests on. The features used need at least `2024.10.0`: plural `triggers:`/`conditions:`/`actions:` and `- trigger:` syntax (`2024.10.0`, HA 2024.10 release notes), `- action:` syntax (`2024.8.0`, HA 2024.8 release notes), collapsible input sections and templated `enabled:` on triggers (`2024.6.0`, HA 2024.6 release notes), `condition` selector (`2023.8.0`, HA 2023.8 release notes), `has_value()` (`2023.4.0`, HA 2023.4 release notes), `entity` selector `filter:` list syntax (`2023.4.0`, `home-assistant/core#87536`), `parallel`, `if`/`then`/`else`, `stop:`, `match: any`, and `duration` selector (`2022.5.0`, HA 2022.5 release notes), and `is_number()` (`2021.12.0`). Per-group retry eligibility uses independent `parallel:` branches rather than mutating outer variables across `if`/`then`, because outer-scope variable propagation from nested `variables:` blocks requires HA `2025.4+`.
