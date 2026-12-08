# Curtains & Blinds v1

Automation blueprint (`v1.0.0`) for scheduled morning opening (weekday/weekend)
and sun-elevation evening closing of position-based curtains and optional
tilt-only blinds, with per-group retries that stop early once done,
close-only restart/reload/gating-release recovery, availability guards, and
optional override/blocker/condition/open-only gating. No helper entities or
companion package template are required.

## Files

- `curtains_and_blinds.yaml` — automation blueprint (`v1.0.0`).
- `CHANGELOG_curtains_and_blinds.md` — version history.

## What the Blueprint Does

- **Triggers (`mode: single`, `max_exceeded: silent`):**
  1. `weekday_open`: time trigger at `weekday_open_time`; acts when `workday_sensor` is `"on"`.
  2. `weekend_open`: time trigger at `weekend_open_time`; acts when `workday_sensor` is `"off"`.
  3. `evening_close`: `numeric_state` trigger on `sun.sun` `elevation` crossing `below: close_sun_elevation` (default `-0.833`); acts when `sun.sun` is available and `rising` is `false`.
  4. `ha_start`: Home Assistant `start` event to run close-only recovery when `sun.sun` is below `close_sun_elevation` and `rising` is `false`.
  5. `reloaded`: `automation_reloaded` event to run close-only recovery under the same sun guard.
  6. `override_off` / `blocker_off`: state triggers (`from: "on"`, `to: "off"`, enabled only when configured) to run close-only recovery when gating clears (`unavailable`/`unknown` → `"off"` and initial `None` → `"off"` do not trigger).
- **Controls (priority order):**
  1. `automation_override` ON → skips all actions; when turned OFF (`on` → `off`), runs close-only recovery.
  2. `blocking_entities` (any ON) → skips all actions; when the last one turns OFF (`on` → `off`), runs close-only recovery.
  3. `extra_conditions` → evaluated once in `actions:` before acting (and re-checked before each retry).
  4. `open_conditions` → evaluated only on morning open paths (`weekday_open`, `weekend_open`, and before each open retry); never blocks `evening_close` or recovery.
  Unavailable or unknown override/blocker states count as OFF (evaluated via positive-match native `condition: state` with `match: any` and `state: "on"` inside `not` in both `conditions:` and `actions:`, which also passes `[]` defaults, supports valid entity registry UUIDs, and fails closed at runtime if a valid configured entity ID has no current state; a deleted or unresolvable registry UUID fails automation validation at load/reload).
- **Actions (`choose` on guarded `trigger_id`):**
  - On `weekday_open` / `weekend_open`: verifies `workday_sensor` natively (`"on"` for weekday, `"off"` for weekend; unavailable/unknown/missing fails closed) and evaluates `open_conditions`. Checks `curtains` and optional `blinds` independently using native `condition: state`: skips any group containing `"unavailable"`, `"unknown"`, or missing entities, opens `curtains` (`cover.open_cover`) if any curtain is `"closed"`, and tilts `blinds` (`cover.set_cover_tilt_position` to `blind_open_tilt`, default `50`) if any blind is `"closed"`.
  - On `evening_close`, `ha_start`, `reloaded`, `override_off`, `blocker_off`, or `manual` (UI Run): checks `sun.sun` (`has_value('sun.sun')`, `elevation < close_sun_elevation`, `rising is sameas false`); when satisfied, skips any unavailable/unknown/missing group, closes `curtains` (`cover.close_cover`) if any curtain is `"open"`, and tilts `blinds` (`cover.set_cover_tilt_position` to `blind_close_tilt`, default `100`) if any blind is `"open"`, independently of curtains. Never opens covers on recovery or manual runs.
  - **Retries:** if any healthy configured group still needs action after the initial send and `retry_count > 0` (default `3`), waits up to `retry_interval` (default `00:07:30`) using `wait_for_trigger` on cover target/unavailable transitions and control activation. Stops early as soon as all healthy groups leave `"closed"` (open) or `"open"` (close), or if override/blockers activate. On timeout, re-checks controls (and `open_conditions` when opening) and re-sends only to the group(s) still not in the target state.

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
| `retries` | `retry_count` | `number` (`0`–`10`) | `3` | Maximum retry attempts after initial send (`0` disables retries) |
| `retries` | `retry_interval` | `duration` | `00:07:30` | Wait window between retry attempts |
| `controls` | `automation_override` | `entity` (`input_boolean`) | `[]` | When ON, skips all actions (unavailable/unknown counts as OFF) |
| `controls` | `blocking_entities` | `entity` (`input_boolean` / `binary_sensor`, multiple) | `[]` | When any is ON, skips all actions (unavailable/unknown counts as OFF) |
| `controls` | `extra_conditions` | `condition` | `[]` | Additional conditions evaluated before acting and before each retry |
| `controls` | `open_conditions` | `condition` | `[]` | Additional conditions checked only for morning opening (and open retries) |

## Setup

1. Ensure you have a workday `binary_sensor` (such as the Home Assistant Workday integration) if you want separate weekday and weekend open times (if you use one schedule all week, point `workday_sensor` to a helper or set both times identically).
2. Create an automation from `Curtains & Blinds (1.0.0)` in the Home Assistant UI (or YAML).
3. Select `curtains` (and optional `blinds`), `workday_sensor`, `weekday_open_time`, and `weekend_open_time`.
4. Optionally adjust `blind_open_tilt`, `close_sun_elevation`, `blind_close_tilt`, **Retries (optional)** (`retry_count`, `retry_interval`), and **Controls & Gating (optional)** (`automation_override`, `blocking_entities`, `extra_conditions`, `open_conditions`).

## Standards Notes

- **"Respect other automations" (`STANDARDS.md` §3):** Not applied. Scheduled morning opening and evening closing are the blueprint's explicit purpose, and cover states change from manual or external triggers that the schedule intentionally overrides.
- **Group-level checks and mixed-group re-send (`STANDARDS.md` §6):** `curtains` and `blinds` are each checked at the group level using native `condition: state` (`match: any`) so registry UUIDs work cleanly without template state reads. If any cover in a healthy group is still `"closed"` (open) or `"open"` (close), commands and retries are sent to that whole group, which re-sends to covers in a mixed group that already reached the target state.
- **Companion package template (`STANDARDS.md` §7):** None needed; this blueprint does not require any helper entities.
- **Minimum Home Assistant version (`2024.10.0`):** Oldest release supporting every feature used: plural `triggers:`/`conditions:`/`actions:` and `- trigger:` syntax (`2024.10.0`, HA 2024.10 release notes), `- action:` syntax (`2024.8.0`, HA 2024.8 release notes), collapsible input sections and templated `enabled:` on triggers (`2024.6.0`, HA 2024.6 release notes), `condition` selector (`2023.8.0`, HA 2023.8 release notes), `has_value()` (`2023.4.0`, HA 2023.4 release notes), `entity` selector `filter:` list syntax (`2023.4.0`, `home-assistant/core#87536`), `if`/`then`/`else`, `stop:`, `match: any`, and `duration` selector (`2022.5.0`, HA 2022.5 release notes), and `is_number()` (`2021.12.0`).
