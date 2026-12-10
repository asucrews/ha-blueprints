# Lights Based on Sun (Offset Restore)

Implementation documentation for `lights_at_sunset.yaml` (`v1.2.1`).

## Source

- Blueprint: `blueprints/automation/lights_at_sunset/v1/lights_at_sunset.yaml`
- Blueprint README: `blueprints/automation/lights_at_sunset/v1/README_lights_at_sunset_v1.md`
- Changelog: `blueprints/automation/lights_at_sunset/v1/CHANGELOG_lights_at_sunset.md`
- Example: `examples/lights_at_sunset/exterior_lights_automation.yaml`

## Scope

Controls two main exterior light groups (plus an optional accent light group) on a configurable sunset/sunrise offset schedule, with an optional fixed daily turn-on time, configurable brightness/kelvin settings, night-phase manual-off restore, restart/reload/gating-release reconciliation, and optional override/blocker/condition gating.

- **Does:** Turn all configured lights on (`brightness_pct`, `color_temp_kelvin`) at `sunset + sunset_offset` and at optional `fixed_on_time`; turn them off unconditionally at `sunrise + sunrise_offset`; restore a group if turned off (requiring `trigger.from_state` and `not_from: [unavailable, unknown]`) while `sun_phase_sensor` equals `"night"`; and check `sun_phase_sensor` at start/reload/gating-release/manual-run time to turn on any configured non-empty light group that has at least one `"off"` light during `"night"`.
- **Does not:** Adjust colour temperature dynamically across the evening, restore `string_lights` independently if only `string_lights` are turned off, catch up a start/reload during twilight once `"night"` begins later, or catch up missed sunrise turn-offs on startup/reload.

## Min HA Version

`2026.12.1` (the release the author runs and tests on; the features used need at least `2024.10.0`, from `max(2024.10.0, 2024.7.0)`: plural `triggers:`/`conditions:`/`actions:` and `- trigger:` syntax [`2024.10.0`], `duration` selector `allow_negative` [`2024.7.0`, `home-assistant/core#116134`], templated `enabled:` and collapsible sections [`2024.6.0`], plus `match: any`, `stop:`, and `not_from` [`2022.5`]).

## Inputs

| Input Group | Input | Type | Default | Purpose |
|---|---|---|---|---|
| `lights` | `front_lights` | `entity` (`light`, multiple) | required | Primary lights controlled on schedule and restored with `string_lights` |
| `lights` | `garage_lights` | `entity` (`light`, multiple) | required | Secondary lights controlled on schedule and restored independently |
| `lights` | `string_lights` | `entity` (`light`, multiple) | `[]` | Optional accent lights turned on with `front_lights` and off at sunrise |
| `lights` | `sun_phase_sensor` | `entity` (`sensor`) | required | Sun phase sensor; must equal `"night"` for manual-off restore and reconcile |
| `timing` | `sunset_offset` | `duration` (`allow_negative: true`) | `{hours: 0, minutes: -45, seconds: 0}` | Offset relative to sunset |
| `timing` | `sunrise_offset` | `duration` (`allow_negative: true`) | `{hours: 0, minutes: 45, seconds: 0}` | Offset relative to sunrise |
| `timing` | `fixed_on_time` | `time` | `""` (disabled) | Optional fixed daily time to also trigger turn-on (minute precision; empty disables) |
| `light_settings` | `brightness_pct` | `number` (`1`–`100` %) | `100` | Brightness percentage when turning lights on or restoring |
| `light_settings` | `color_temp_kelvin` | `color_temp` (`2000`–`6500` K) | `6500` | Colour temperature in Kelvin when turning lights on or restoring |
| `controls` | `automation_override` | `entity` (`input_boolean`) | `[]` | When ON, skips all actions (unavailable/unknown counts as OFF) |
| `controls` | `blocking_entities` | `entity` (`input_boolean` / `binary_sensor`, multiple) | `[]` | When any is ON, skips all actions (unavailable/unknown counts as OFF) |
| `controls` | `extra_conditions` | `condition` | `[]` | Additional conditions evaluated once in `actions:` before acting |

## Behavior

- **Mode:** `single` with `max_exceeded: silent` (every action is immediate; overlapping events are duplicates and dropped cleanly).
- **Triggers:**
  - `sunset_offset`: `sun` sunset, `offset: !input sunset_offset` (default `-00:45:00`).
  - `sunrise_offset`: `sun` sunrise, `offset: !input sunrise_offset` (default `00:45:00`).
  - `front_door_manual_off`: `front_lights` transitions `to: "off"` with `not_from: [unavailable, unknown]`.
  - `garage_door_manual_off`: `garage_lights` transitions `to: "off"` with `not_from: [unavailable, unknown]`.
  - `now`: `template` trigger using `trigger_variables.fixed_on_time` (enabled when non-empty). When non-empty, fires when `now().hour` and `now().minute` match `today_at(fixed_on_time)`; when empty (`""`), disabled and evaluates to `false`.
  - `ha_start`: `homeassistant` `start` event.
  - `reloaded`: `automation_reloaded` event.
  - `override_off` / `blocker_off`: state triggers `from: "on"`, `to: "off"` (enabled when configured), so `unavailable`/`unknown` → `"off"` and initial publication (`None` → `"off"`) do not trigger a reconcile.
- **Conditions:** Uses native `condition: state` with `match: any` and `state: "on"` inside `not` for both `automation_override` and `blocking_entities` (so `unavailable`/`unknown` counts as OFF, `[]` defaults pass, valid entity registry UUIDs resolve natively without template state reads, and a valid configured entity ID with no current state fails closed). A deleted or unresolvable registry UUID input is rejected by Home Assistant during automation validation at load/reload (see **Known Limits**). `extra_conditions` is evaluated once inside `actions:` so manual UI runs and triggered runs share the same single evaluation.
- **Actions:**
  1. Re-checks `automation_override` and `blocking_entities` using the same positive-match native `condition: state` (`match: any`, `state: "on"` inside `not`) guard (catching manual UI runs where top-level `conditions:` are skipped and failing closed to `else: stop` if an entity is active or a valid entity ID has no current state), then evaluates `extra_conditions` once (stopping with a reason on failure).
  2. Branches on guarded `trigger_id` (`'manual'` when `trigger` is undefined) with `choose`:
     - `sunset_offset` or `now`: turns on configured `front_lights`, `string_lights`, and `garage_lights` at `brightness_pct` and `color_temp_kelvin` (re-sending settings intentionally, as in `1.1.0`).
     - `sunrise_offset`: sends an unconditional `light.turn_off` to configured `front_lights`, `string_lights`, and `garage_lights`.
     - `front_door_manual_off`: requires `trigger.from_state` (`None → off` on initial publication stops with a reason), then checks `sun_phase_sensor` with native `condition: state` (dedicated `unavailable`/`unknown` stop branch, then positive `state: "night"` `if`/`else` guard stopping in `else:` if it has no current state or is not `"night"`); when `"night"`, turns on configured `front_lights` and `string_lights` (`brightness_pct`, `color_temp_kelvin`).
     - `garage_door_manual_off`: requires `trigger.from_state` (`None → off` on initial publication stops with a reason), then checks `sun_phase_sensor` with native `condition: state` (dedicated `unavailable`/`unknown` stop branch, then positive `state: "night"` `if`/`else` guard stopping in `else:` if it has no current state or is not `"night"`); when `"night"`, turns on configured `garage_lights` (`brightness_pct`, `color_temp_kelvin`).
     - `ha_start`, `reloaded`, `override_off`, `blocker_off`, or `manual`: checks `sun_phase_sensor` at that moment only using native `condition: state` (dedicated `unavailable`/`unknown` stop branch, then positive `state: "night"` `if`/`else` guard stopping in `else:` if it has no current state or is not `"night"`); when `"night"`, checks each non-empty group (`front_lights`, `string_lights`, `garage_lights`) with a native `condition: state` (`match: any`, `state: "off"`) and calls `light.turn_on` on that whole group (`brightness_pct`, `color_temp_kelvin`) whenever at least one light in the group is `"off"`. Never turns lights off on start, reload, or gating release.

## Known Limits

- `override_off` and `blocker_off` match `from: "on"` to `"off"` only, so `unavailable`/`unknown` → `"off"` and initial entity publication (`None` → `"off"`) do not trigger a reconcile (gating never changed, since `unavailable`/`unknown` already counts as OFF). Accepted gap: if an active override or blocker goes `on` → `unavailable` → `off`, the block releases without an immediate reconcile; the next scheduled or manual event catches up.
- Deleted registry UUID vs. missing state: Home Assistant rejects a deleted or unresolvable entity selected by registry UUID during automation validation at load/reload, so the automation will not load until you reselect or clear the stale input. Only a valid entity ID that has no current state reaches runtime and takes the fail-closed stop.
- Restart/reload recovery checks `sun_phase_sensor` at start or reload time only (no night-entry trigger catches up a start during twilight): a sunset, sunrise, or fixed-time event missed while Home Assistant was down or reloading is only caught up for turn-on if `sun_phase_sensor` is already `"night"` at that moment; a missed sunrise turn-off is not caught up on start or reload.
- During reconcile, if any light in a group is `"off"`, `light.turn_on` is called for that whole group, which re-sends `brightness_pct` and `color_temp_kelvin` to any lights in that mixed group that are already `"on"`.
- Turning off `string_lights` alone does not trigger a night restore; they are restored alongside `front_lights`.
- Runs in `mode: single` (`max_exceeded: silent`): overlapping events arriving while a run is already in progress are dropped.
- A manual Run from the UI takes the reconcile path (turns on any configured non-empty light group with at least one `"off"` light only when `sun_phase_sensor` is `"night"`, and still enforces override, blocking entities, and `extra_conditions`).

## Setup Order

1. Confirm a `sensor` entity exists that reports `"night"` during nighttime (no companion helper entities or package template needed).
2. Install `blueprints/automation/lights_at_sunset/v1/lights_at_sunset.yaml`.
3. Create an automation from `Lights Based on Sun (Offset Restore) (1.2.1)` and select `front_lights`, `garage_lights`, optional `string_lights`, and `sun_phase_sensor`.
4. Optionally configure **Timing** (`sunset_offset`, `sunrise_offset`, `fixed_on_time`), **Light settings (optional)** (`brightness_pct`, `color_temp_kelvin`), and **Controls & Gating (optional)** (`automation_override`, `blocking_entities`, `extra_conditions`).
