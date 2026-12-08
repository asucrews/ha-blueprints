# Curtains & Blinds

Implementation documentation for `curtains_and_blinds.yaml` (`v1.0.0`).

## Source

- Blueprint: `blueprints/automation/curtains_and_blinds/v1/curtains_and_blinds.yaml`
- Blueprint README: `blueprints/automation/curtains_and_blinds/v1/README_curtains_and_blinds_v1.md`
- Changelog: `blueprints/automation/curtains_and_blinds/v1/CHANGELOG_curtains_and_blinds.md`
- Example: `examples/curtains_and_blinds/living_room_automation.yaml`

## Scope

Controls position-based curtain covers and optional tilt-only blind covers on a weekday/weekend morning open schedule and a sun-elevation evening close schedule, with bounded per-group retries, close-only restart/reload/gating-release recovery, native availability safety, and optional gating controls.

- **Does:** Open `curtains` (`cover.open_cover`) and tilt optional `blinds` (`cover.set_cover_tilt_position` to `blind_open_tilt`) at `weekday_open_time` (when `workday_sensor` is `"on"`) or `weekend_open_time` (when `workday_sensor` is `"off"`), subject to `open_conditions`; close `curtains` (`cover.close_cover`) and tilt `blinds` (to `blind_close_tilt`) independently when `sun.sun` `elevation` crosses below `close_sun_elevation` while `rising` is `false`; retry only groups still reporting `"closed"` (open) or `"open"` (close) up to `retry_count` times spaced by `retry_interval`, stopping early once done; and run close-only recovery on `homeassistant` `start`, `automation_reloaded`, `override_off`, `blocker_off`, and manual UI runs when `sun.sun` is below `close_sun_elevation` and `rising` is `false`.
- **Does not:** Open covers on restart, reload, gating release, or manual UI runs; act on `unavailable`, `unknown`, or missing cover groups; catch up closes after solar midnight (`rising: true`); or apply `respect_others` (scheduled cover control is the blueprint's explicit purpose).

## Min HA Version

`2024.10.0` (oldest release supporting every feature used: plural `triggers:`/`conditions:`/`actions:` and `- trigger:` syntax [`2024.10.0`, HA 2024.10 release notes], `- action:` syntax [`2024.8.0`, HA 2024.8 release notes], collapsible input sections with `icon`/`description` and templated `enabled:` on triggers [`2024.6.0`, HA 2024.6 release notes / blueprint schema docs], `condition` selector [`2023.8.0`, HA 2023.8 release notes], `has_value()` [`2023.4.0`, HA 2023.4 release notes], `entity` selector `filter:` list syntax [`2023.4.0`, `home-assistant/core#87536`], `if`/`then`/`else`, `stop:`, `match: any` on state conditions, and `duration` selector [`2022.5.0`, HA 2022.5 release notes], plus `is_number()` [`2021.12.0`]).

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
| `retries` | `retry_count` | `number` (`0`–`10`) | `3` | Maximum retry attempts after initial send (`0` disables retries) |
| `retries` | `retry_interval` | `duration` | `{hours: 0, minutes: 7, seconds: 30}` | Wait window between retry attempts |
| `controls` | `automation_override` | `entity` (`input_boolean`) | `[]` | When ON, skips all actions; turning OFF reconciles evening/night close |
| `controls` | `blocking_entities` | `entity` (`input_boolean` / `binary_sensor`, multiple) | `[]` | When any is ON, skips all actions; last OFF reconciles evening/night close |
| `controls` | `extra_conditions` | `condition` | `[]` | Additional conditions evaluated before acting and before each retry |
| `controls` | `open_conditions` | `condition` | `[]` | Additional conditions checked only for morning opening (and open retries) |

## Behavior

- **Mode:** `single` with `max_exceeded: silent` (a newer trigger arriving while an active run or retry loop is already driving covers to their target state is redundant and dropped cleanly).
- **Triggers:**
  - `weekday_open`: `time` trigger at `weekday_open_time`.
  - `weekend_open`: `time` trigger at `weekend_open_time`.
  - `evening_close`: `numeric_state` trigger on `sun.sun` `attribute: elevation`, `below: !input close_sun_elevation`.
  - `ha_start`: `homeassistant` `start` event.
  - `reloaded`: `automation_reloaded` event.
  - `override_off` / `blocker_off`: state triggers `from: "on"`, `to: "off"` (enabled when configured), so `unavailable`/`unknown` → `"off"` and initial publication (`None` → `"off"`) do not trigger recovery.
- **Conditions:**
  - Uses native `condition: state` with `match: any` and `state: "on"` inside `not` for `automation_override` and `blocking_entities` (so `unavailable`/`unknown` counts as OFF, `[]` defaults pass, and valid entity registry UUIDs resolve natively).
  - Short-circuits `weekday_open` (`workday_sensor == "on"`), `weekend_open` (`workday_sensor == "off"`), and `evening_close` (`sun_is_setting`) via `or` conditions so a non-matching time trigger never acquires the `single`-mode lock (e.g., if both open times match).
  - `extra_conditions` and `open_conditions` are evaluated inside `actions:` so manual UI runs and triggered runs share the same single evaluation.
- **Actions:**
  1. Re-checks `automation_override` and `blocking_entities` via positive-match native `if` guards (catching manual UI runs and failing closed to `else: stop` if active or if a configured entity has no state), then evaluates `extra_conditions` (`else: stop`).
  2. Branches on guarded `trigger_id` (`'manual'` when `trigger` is undefined) with `choose`:
     - `weekday_open` / `weekend_open`: re-verifies `workday_sensor` natively (`"on"` / `"off"`), evaluates `open_conditions` (`else: stop`), and runs the open + retry sequence.
     - `evening_close`, `ha_start`, `reloaded`, `override_off`, `blocker_off`, or `manual`: evaluates `sun_is_below_threshold_and_setting` (`has_value('sun.sun')`, `elevation < close_sun_elevation`, `rising is sameas false`); when true, runs the close + retry sequence.
  3. **Open / Close & Retry sequence:**
     - Checks `curtains` and optional `blinds` independently: skips any group where `condition: state` (`match: any`, `[unavailable, unknown]`) matches or raises (missing entity), and commands the group only if at least one entity is `"closed"` (open) or `"open"` (close).
     - If no healthy group needs action, stops immediately with a reason distinguishing skipped unavailable/unknown/missing groups from already-at-target covers.
     - Otherwise, if `retry_count > 0`, runs up to `retry_count` iterations: waits up to `retry_interval` using a deadline-bounded `repeat` around `wait_for_trigger` (listening for cover target/`unavailable`/`unknown` changes and override/blocker activation), stops early as soon as all healthy groups are done or gating activates, and on timeout re-checks controls (plus `open_conditions` when opening) before re-sending only to groups still not in the target state.

## Known Limits

- `override_off` and `blocker_off` match `from: "on"` to `"off"` only, so `unavailable`/`unknown` → `"off"` and initial publication (`None` → `"off"`) do not trigger recovery. Accepted gap: if an active override or blocker goes `on` → `unavailable` → `off`, the block releases without immediate recovery until the next scheduled or manual event.
- Deleted registry UUID vs. missing state: Home Assistant rejects a deleted or unresolvable entity selected by registry UUID during automation validation at load/reload, so the automation will not load until you reselect or clear the stale input. Only a valid entity ID with no current state reaches runtime and takes the fail-closed stop.
- `sun.sun`'s `rising` attribute flips `true` at solar midnight: restart/reload recovery closes open covers between the evening close crossing and solar midnight while `elevation < close_sun_elevation` and `rising` is `false`. Pre-dawn restarts after solar midnight do not auto-close, and missed morning opens are never caught up on restart or reload.
- Group-level checks (`match: any`): if any cover in a healthy group needs action, the command (and any retry) is sent to that whole group, re-sending to covers in a mixed group that already reached the target state.
- Unavailable/unknown/missing cover groups: if any entity in a group is `unavailable`, `unknown`, or missing, that entire group is skipped without acting; a healthy sibling group still runs.
- Retry stopping condition: checks `"closed"` (on open) or `"open"` (on close), so a cover reporting `"opening"` or `"closing"` at a check boundary is treated as no longer needing a re-send.
- Runs in `mode: single` (`max_exceeded: silent`): overlapping triggers arriving while a run (including its retry window, default up to 22.5 min) is active are dropped silently. With overlapping morning/evening times, a close trigger during an active morning retry loop would be dropped.
- A manual Run from the UI takes the close-only recovery path (closing any open covers only when `sun.sun` `elevation < close_sun_elevation` and `rising` is `false`, while enforcing override, blocking entities, and `extra_conditions`).
- Tilt-only blinds (such as SwitchBot Blind Tilt) can report `"closed"` at both tilt extremes (`0` and `100`) and `"open"` near `50`, so `blinds` always receive `cover.set_cover_tilt_position` using `blind_open_tilt` / `blind_close_tilt`.

## Setup Order

1. Confirm your curtain entity supports `open_cover`/`close_cover` and any optional blind entity supports `set_cover_tilt_position`, and verify a workday `binary_sensor` exists.
2. Install `blueprints/automation/curtains_and_blinds/v1/curtains_and_blinds.yaml`.
3. Create an automation from `Curtains & Blinds (1.0.0)` and select `curtains`, optional `blinds`, `workday_sensor`, `weekday_open_time`, and `weekend_open_time`.
4. Optionally configure `blind_open_tilt`, `close_sun_elevation`, `blind_close_tilt`, **Retries (optional)** (`retry_count`, `retry_interval`), and **Controls & Gating (optional)** (`automation_override`, `blocking_entities`, `extra_conditions`, `open_conditions`).
