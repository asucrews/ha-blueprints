# CHANGELOG — Lights Based on Sun (Offset Restore)

## v1.2.1 — 2026-12-10 — Minimum Home Assistant 2026.12.1 (#56)

- Minimum Home Assistant version raised to 2026.12.1 (`min_version`). No behaviour change.

## v1.2.0

Brought up to `STANDARDS.md` with configurable offsets and light settings,
restart/reload recovery, startup-safe manual-off triggers, and override/blocker/condition
gating.

- **Header & docs (Section 1):** Bumped to `1.2.0`, set `min_version` to `2024.10.0` (`max(2024.10.0, 2024.7.0)`: oldest release supporting plural `triggers:`/`conditions:`/`actions:` and `- trigger:` syntax [`2024.10.0`], alongside `duration` selector `allow_negative` [added in HA `2024.7.0` via `home-assistant/core#116134`], templated `enabled:`, `match: any`, `stop:`, and `not_from`), and structured `description` into `HOW IT WORKS`, `CONTROLS (priority order)`, and `KNOWN LIMITS (v1.2.0)`.
- **Inputs, light settings, timing & controls (Sections 2–3):** Grouped inputs
  into `Lights`, `Timing`, `Light settings (optional)`, and
  `Controls & Gating (optional)` (`automation_override`, `blocking_entities`,
  `extra_conditions`), added section icons and input descriptions, added
  optional `sunset_offset` (duration with `allow_negative: true`, default
  `{hours: 0, minutes: -45, seconds: 0}`), `sunrise_offset` (duration with
  `allow_negative: true`, default `{hours: 0, minutes: 45, seconds: 0}`),
  `brightness_pct` (`1`–`100`, default `100`), and `color_temp_kelvin`
  (`2000`–`6500` K, default `6500`). Existing input keys and defaults are
  unchanged so existing instances keep identical behaviour.
- **Gating & priority order:** `automation_override` ON skips all actions; any
  `blocking_entities` ON skips all actions; `extra_conditions` is evaluated once
  in `actions:` before acting (with an explicit stop reason on failure).
  Override and blocker checks in both `conditions:` and `actions:` use
  positive-match native `condition: state` (`match: any`, `state: "on"` inside
  `not`), so `unavailable`/`unknown` states count as OFF, `[]` defaults pass
  cleanly, valid entity registry UUIDs resolve natively, valid configured
  entity IDs with no current state fail closed at runtime (skip/stop via
  `else:`, whereas deleted registry UUIDs fail validation at load/reload), and
  turning OFF (`from: "on"` to `"off"`) triggers a night-phase reconciliation
  run.
- **Syntax, concurrency & robustness (Sections 4–6):** Migrated to
  `triggers:` / `conditions:` / `actions:`, kept existing trigger IDs
  (`sunset_offset`, `sunrise_offset`, `front_door_manual_off`,
  `garage_door_manual_off`, `now`), added `ha_start` (`homeassistant start`),
  `reloaded` (`automation_reloaded`), `override_off`, and `blocker_off`
  (with `enabled:` templates for optional inputs), gated `now` with `enabled:`
  when `fixed_on_time` is empty, kept `mode: single` with `max_exceeded: silent`
  and documented why, guarded `trigger_id` so manual UI runs take the reconcile
  path safely, required `trigger.from_state` on manual-off branches so initial
  `None → off` publication stops cleanly with a reason, and replaced template
  state reads on input entities with positive-match native `condition: state`
  checks (including a dedicated `unavailable`/`unknown` stop branch followed by
  a positive `state: "night"` `if`/`else` stop so any non-`"night"` or
  missing-state `sun_phase_sensor` stops cleanly).
- **Deliberate behaviour improvements:**
  - **Restart/reload & gating-release recovery:** On `ha_start`, `reloaded`,
    `override_off`, `blocker_off`, and manual UI runs, checks `sun_phase_sensor`
    at that moment only (a start during twilight is not caught up later). If
    `sun_phase_sensor` is `"night"`, checks each non-empty configured group
    (`front_lights`, `string_lights`, `garage_lights`) with `condition: state`
    (`match: any`, `state: "off"`) and calls `light.turn_on` on each group that
    has at least one `"off"` light (at `brightness_pct` and `color_temp_kelvin`),
    which re-sends settings to already-on lights in a mixed group. Outside
    `"night"` (or when `sun_phase_sensor` is unavailable/unknown), stops with no
    action so evening restarts before astronomical night never undo the sunset
    turn-on.
  - **Power-blip / startup safety on manual-off triggers:** Added
    `not_from: [unavailable, unknown]` to `front_door_manual_off` and
    `garage_door_manual_off` so recovering from `unavailable` or `unknown` to
    `"off"` no longer triggers a night restore.
  - **Gating-release trigger safety (`override_off`, `blocker_off`):** Added
    `from: "on"` alongside `to: "off"` so `unavailable`/`unknown` → `"off"` or
    initial publication (`None` → `"off"`) does not trigger a reconcile when
    gating never changed; documented the accepted `on` → `unavailable` → `off`
    gap (next scheduled or manual event catches up) in `KNOWN LIMITS`.
  - **Registry UUID vs. missing-state limits:** Documented in `KNOWN LIMITS`
    and blueprint docs that a deleted/unresolvable entity selected by registry
    UUID fails Home Assistant automation validation at load/reload (reselect or
    clear the stale input), whereas a valid entity ID with no current state
    takes the runtime fail-closed stop.

## v1.1.0

Promoted from legacy and generalized inputs for public reuse.

- Promoted `lights_at_sunset.yaml` from legacy into `blueprints/automation/lights_at_sunset/v1/` with updated `source_url`, `author: asucrews`, and `Version: 1.1.0` description line.
- Made input labels and descriptions generic (`Primary Lights`, `Secondary Lights`, `Accent Lights (Optional)`, `Sun Phase Sensor`).
- Removed the default entity from `sun_phase_sensor` so instances explicitly select their sun phase sensor.
- Added optional `fixed_on_time` (`time` selector, default `""` = disabled) and replaced the hard-coded fixed time trigger with a template trigger (`id: now`) that fires at the configured hour/minute when set and evaluates to `false` (no-op) when empty (minute precision; seconds ignored).
- Preserved sunset/sunrise offset triggers, manual-off restore triggers, brightness (`100%`), color temperature (`6500 K`), and `mode: single` behavior.
