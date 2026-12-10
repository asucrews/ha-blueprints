# Curtains & Blinds

Implementation documentation for `curtains_and_blinds.yaml` (`v1.0.1`).

## Source

- Blueprint: `blueprints/automation/curtains_and_blinds/v1/curtains_and_blinds.yaml`
- Blueprint README: `blueprints/automation/curtains_and_blinds/v1/README_curtains_and_blinds_v1.md`
- Changelog: `blueprints/automation/curtains_and_blinds/v1/CHANGELOG_curtains_and_blinds.md`
- Example: `examples/curtains_and_blinds/living_room_automation.yaml`

## Scope

Controls position-based curtain covers and optional tilt-only blind covers on a weekday/weekend morning open schedule and a sun-elevation evening close schedule, with bounded per-group retries, close-only restart/reload/gating-release recovery, native availability safety, and optional gating controls.

- **Does:** Open `curtains` (`cover.open_cover`) and tilt optional `blinds` (`cover.set_cover_tilt_position` to `blind_open_tilt`) at `weekday_open_time` (when `workday_sensor` is `"on"`) or `weekend_open_time` (when `workday_sensor` is `"off"`), subject to `open_conditions`; close `curtains` (`cover.close_cover`) and tilt `blinds` (to `blind_close_tilt`) independently when `sun.sun` `elevation` crosses below `close_sun_elevation` while `rising` is `false`; on scheduled open and scheduled `evening_close`, send up to `retry_count` total attempts per eligible group (including the initial send; default `3` at `0`, `7.5`, and `15` min) spaced by `retry_interval` (minimum `1` minute), excluding any group skipped or already at target on the first send and stopping each group's branch early once done; and run single-send close-only recovery (no retry loop) on `homeassistant` `start`, `automation_reloaded`, `override_off`, `blocker_off`, and manual UI runs when `sun.sun` is below `close_sun_elevation` and either `rising` is `false` or current local time is before the earlier of `weekday_open_time` and `weekend_open_time`.
- **Does not:** Open covers on restart, reload, gating release, or manual UI runs; retry recovery close sends; retry a group that was skipped or already at target on a run's first send; act on `unavailable`, `unknown`, or missing cover groups; catch up closes after the earliest open time while `rising` is `true`; or apply `respect_others` (scheduled cover control is the blueprint's explicit purpose).

## Min HA Version

`2026.12.1` (the release the author runs and tests on; the features used need at least `2024.10.0`: plural `triggers:`/`conditions:`/`actions:` and `- trigger:` syntax [`2024.10.0`, HA 2024.10 release notes], `- action:` syntax [`2024.8.0`, HA 2024.8 release notes], collapsible input sections with `icon`/`description` and templated `enabled:` on triggers [`2024.6.0`, HA 2024.6 release notes / blueprint schema docs], `condition` selector [`2023.8.0`, HA 2023.8 release notes], `has_value()` [`2023.4.0`, HA 2023.4 release notes], `entity` selector `filter:` list syntax [`2023.4.0`, `home-assistant/core#87536`], `parallel`, `if`/`then`/`else`, `stop:`, `match: any` on state conditions, and `duration` selector [`2022.5.0`, HA 2022.5 release notes], plus `is_number()` [`2021.12.0`]). Per-group retry isolation uses `parallel:` branches rather than outer-scope `variables:` updates across `if`/`then` (which require HA `2025.4+`).

## Inputs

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
| `retries` | `retry_interval` | `duration` | `{hours: 0, minutes: 7, seconds: 30}` | Wait window between attempts (floored to minimum `1` minute / `60` s) |
| `controls` | `automation_override` | `entity` (`input_boolean`) | `[]` | When ON, unavailable, unknown, or missing, skips all actions (fail closed); transitioning to `"off"` reconciles evening/night close |
| `controls` | `blocking_entities` | `entity` (`input_boolean` / `binary_sensor`, multiple) | `[]` | When any is ON, unavailable, unknown, or missing, skips all actions (fail closed); last transition to `"off"` reconciles evening/night close |
| `controls` | `extra_conditions` | `condition` | `[]` | Additional conditions evaluated before acting and before each retry |
| `controls` | `open_conditions` | `condition` | `[]` | Additional conditions checked only for morning opening (and open retries) |

## Behavior

- **Mode:** `queued` with `max: 10` and `max_exceeded: silent` (a scheduled open that fires while an active close or recovery run—including a slow cover service call—is still in progress waits in the queue and executes right after it instead of being dropped; queued recovery runs are close-only and state-checked, sun/time windows re-evaluate after leaving the queue, and a full queue past 10 drops extra triggers silently; a scheduled open can wait behind the evening retry window of default 15 min first-to-last attempt plus service-call time).
- **Triggers:**
  - `weekday_open`: `time` trigger at `weekday_open_time`.
  - `weekend_open`: `time` trigger at `weekend_open_time`.
  - `evening_close`: `numeric_state` trigger on `sun.sun` `attribute: elevation`, `below: !input close_sun_elevation`.
  - `ha_start`: `homeassistant` `start` event.
  - `reloaded`: `automation_reloaded` event.
  - `override_off` / `blocker_off`: state triggers `to: "off"` (enabled when configured), so transitions to `"off"` from `"on"`, `"unavailable"`, `"unknown"`, or the first report of `"off"` after the listener attaches trigger close-only recovery once gating clears (and never open covers).
- **Conditions:**
  - Uses native `condition: state` with `match: any` and `state: ["on", unknown, unavailable]` inside `not` for `automation_override` and `blocking_entities` (so `on`, `unknown`, `unavailable`, and missing entities fail closed, `[]` defaults pass, and valid entity registry UUIDs resolve natively).
  - Short-circuits `weekday_open` (`workday_sensor == "on"`), `weekend_open` (`workday_sensor == "off"`), and `evening_close` (`sun_is_setting`, evaluated at trigger time before queuing) via `or` conditions so a non-matching time or rising trigger never enters the queue (e.g., if both open times match).
  - `extra_conditions` and `open_conditions` are evaluated inside `actions:` so manual UI runs and triggered runs share the same single evaluation.
- **Actions:**
  1. Re-checks `automation_override` and `blocking_entities` via positive-match native `if` guards (catching manual UI runs and failing closed to `else: stop` if active, offline, or missing), then evaluates `extra_conditions` (`else: stop`).
  2. Branches on guarded `trigger_id` (`'manual'` when `trigger` is undefined) with `choose`:
     - `weekday_open` / `weekend_open`: re-verifies `workday_sensor` natively (`"on"` / `"off"`), evaluates `open_conditions` (`else: stop`), and runs the per-group open + retry `parallel:` branches.
     - `evening_close`, `ha_start`, `reloaded`, `override_off`, `blocker_off`, or `manual`: evaluates `sun.sun` (and `now()` for recovery) directly in the action sequence after leaving the queue (so a queued recovery spanning the morning open cutoff sends nothing): `evening_close` checks `has_value('sun.sun')`, `elevation < close_sun_elevation`, and `rising is sameas false`, while recovery triggers (`ha_start`, `reloaded`, `override_off`, `blocker_off`, `manual`) check `elevation < close_sun_elevation` and either `rising is sameas false` or current local time is before the earlier of `weekday_open_time` and `weekend_open_time`; when true, runs the per-group close `parallel:` branches (retrying only on `evening_close`).
  3. **Open / Close & Per-Group Retry sequence (`parallel:`):**
     - Each group (`curtains` and optional `blinds`) runs in its own branch: skips any group where `condition: state` (`match: any`, `[unavailable, unknown]`) matches or raises (missing entity) immediately without waiting while recording a trace marker at that group's availability check.
     - If any entity in a healthy group is observed moving in the opposite direction at the first send (`"closing"` before an open; `"opening"` before a close), that branch performs one bounded wait (up to `2` minutes) via `wait_for_trigger` for the resting state (plus override/blocker transitions) and then rechecks availability, still-moving (skipping with a recorded trace alias and `*_skipped_reason` if still moving after `2` minutes), override/blockers, `extra_conditions`, `workday_sensor` and `open_conditions` (for open), and the fresh sun/time guard (for close) before commanding the group if at least one entity is `"closed"` (open) or `"open"` (close).
     - Any group skipped (unavailable, unknown, or missing) or already at target on the first send stops its branch immediately and is excluded from that run's retry checks and sends.
     - On recovery paths (`ha_start`, `reloaded`, `override_off`, `blocker_off`, `manual`), each branch ends immediately after at most one close send (no retry loop).
     - On scheduled `weekday_open`, `weekend_open`, and `evening_close`, if a group received an initial send and `retry_count > 1` (default `3`, counting the initial send), that group's branch runs up to `retry_count - 1` retry iterations: waits up to `retry_interval` (floored to minimum `60` s) using a deadline-bounded `repeat` around `wait_for_trigger` (listening for that group's target/`unavailable`/`unknown` changes and override/blocker `"on"`/`unknown`/`unavailable` transitions, capped at `20` cover-state wakeups before waiting out any remaining time to the deadline on override/blockers and `delay`), stops that branch early as soon as its covers leave `"closed"` (open) / `"open"` (close) or gating becomes active or offline (without waiting for its sibling), and on timeout re-checks controls (plus `open_conditions` when opening) and fresh group availability before re-sending to that group.

## Known Limits

- `override_off` and `blocker_off` trigger on any state transition `to: "off"` (including from `"on"`, `"unavailable"`, `"unknown"`, or the first report of `"off"` after the listener attaches) when configured; because recovery is close-only (never opens), a transition from `unavailable` or `unknown` to `"off"` safely reconciles evening/night close once all override and blocking entities are `"off"` and never opens covers.
- Deleted registry UUID vs. missing state: Home Assistant rejects a deleted or unresolvable entity selected by registry UUID during automation validation at load/reload, so the automation will not load until you reselect or clear the stale input. Only a valid entity ID with no current state reaches runtime and takes the fail-closed stop.
- Recovery across solar midnight: `sun.sun`'s `rising` attribute flips `true` at solar midnight. Scheduled `evening_close` requires `rising` to be `false`, whereas recovery paths (`ha_start`, `reloaded`, `override_off`, `blocker_off`, `manual`) close whenever `elevation < close_sun_elevation` and either `rising` is `false` or current local time is before the earlier of `weekday_open_time` and `weekend_open_time`. After that earliest open time while rising, recovery stops auto-closing (preserving morning or manually opened covers before winter sunrise), and missed morning opens are never caught up on restart or reload.
- Group-level checks (`match: any`): if any cover in a healthy group needs action, the command (and any retry) is sent to that whole group, re-sending to covers in a mixed group that already reached the target state.
- Unavailable/unknown/missing cover groups: if any entity in a group is `unavailable`, `unknown`, or missing, that entire group is skipped without acting (with its skip recorded in the trace at that group's availability check) while a healthy sibling group still runs. A group skipped (or already at target) on a run's first send stays excluded from that run's retry checks and sends until the next qualifying trigger.
- Parallel-branch traces: `curtains` and `blinds` run in independent `parallel:` branches, so branch-level `stop` reasons and `*_skipped_reason` variables are recorded on each branch step in Home Assistant traces rather than as a top-level automation stop, and the overall run finishes cleanly once both branches complete.
- Retry stopping condition, per-group independence, and wakeup cap: checks `"closed"` (on open) or `"open"` (on close), so a cover reporting `"opening"` or `"closing"` at a check boundary is treated as no longer needing a re-send. `curtains` and `blinds` retry in independent `parallel:` branches, so one group reaching target stops its own branch early without waiting for its sibling. `retry_interval` is floored to a minimum of `1` minute (`60` seconds), and each wait window caps cover-state wakeups at `20` before waiting out any remaining time to the deadline.
- Moving-cover wait at first send: if a healthy group has any entity reporting `"closing"` before a morning open or `"opening"` before a close, that group's branch waits up to `2` minutes for the resting state and rechecks availability, gating, `workday_sensor` / `open_conditions` (for open), and the sun/time window (for close) before sending; if still moving after `2` minutes, that group is skipped and recorded in the trace. Groups initially `unavailable`, `unknown`, or missing skip immediately without waiting.
- Runs in `mode: queued` (`max: 10`, `max_exceeded: silent`): a scheduled open that fires while an active close or recovery run (including a slow cover service call) is still in progress waits in the queue and runs right after it instead of being dropped (note: a scheduled open can wait behind the evening retry window — default `15` min first-to-last attempt — plus service-call time). Recovery triggers (`ha_start`, `reloaded`, `override_off`, `blocker_off`, `manual`) send close once with no retry loop and exit immediately, any queued recovery run is close-only and state-checked, and recovery/close sun-time guards are evaluated inside the action sequence so a queued recovery spanning the open cutoff sends nothing. Up to `10` total runs (`1` active plus `9` queued) are kept; a full queue still drops extra triggers silently.
- A manual Run from the UI takes the close-only recovery path (sending close once with no retry loop when `sun.sun` `elevation < close_sun_elevation` and either `rising` is `false` or current local time is before the earlier of `weekday_open_time` and `weekend_open_time`, while enforcing override, blocking entities, and `extra_conditions`).
- Tilt-only blinds (such as SwitchBot Blind Tilt) can report `"closed"` at both tilt extremes (`0` and `100`) and `"open"` near `50`, so `blinds` always receive `cover.set_cover_tilt_position` using `blind_open_tilt` / `blind_close_tilt`.

## Setup Order

1. Confirm your curtain entity supports `open_cover`/`close_cover` and any optional blind entity supports `set_cover_tilt_position`, and verify a workday `binary_sensor` exists.
2. Install `blueprints/automation/curtains_and_blinds/v1/curtains_and_blinds.yaml`.
3. Create an automation from `Curtains & Blinds (1.0.1)` and select `curtains`, optional `blinds`, `workday_sensor`, `weekday_open_time`, and `weekend_open_time`.
4. Optionally configure `blind_open_tilt`, `close_sun_elevation`, `blind_close_tilt`, **Retries (optional)** (`retry_count`, `retry_interval`), and **Controls & Gating (optional)** (`automation_override`, `blocking_entities`, `extra_conditions`, `open_conditions`).
