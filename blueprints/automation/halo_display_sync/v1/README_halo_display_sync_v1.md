# Halo Display Sync v1

Automation blueprint (`v1.0.0`, `min_version: 2026.12.1`) that keeps a display device's LED ring and screen backlight in sync with a daily off window and day/dim brightness schedule, restores them after reboots or Home Assistant restarts, and corrects manual changes after a grace period.

## Files

- `halo_display_sync.yaml` — automation blueprint (`v1.0.0`).
- `CHANGELOG_halo_display_sync.md` — version history.

## What the Blueprint Does

- **Desired-state reconciliation:** Every path computes the target state from `now()`:
  1. **Off window** (`off_start` to `off_end`; `start > end` crosses midnight; `start == end` disables the off window) → both lights `off`.
  2. **Dim period** (`dim_enabled` ON, and `dim_entity` ON when set or `sun.sun` `below_horizon` when empty) → both lights `on` at `dim_ring_pct` / `dim_screen_pct`. Outside the off window with `dim_enabled` ON, an unavailable/unknown dim source stops as a no-op (holds current levels) until `dim_change` recovers.
  3. **Day period** → both lights `on` at `day_ring_pct` / `day_screen_pct`.
- **Colour and effect preservation:** Writes only lights that are off target (`light.turn_on` with `brightness_pct` only, or `light.turn_off` when off), skipping lights already within `tolerance_pct`. Ring colour and effect are never modified.
- **Triggers:** `off_start`, `off_end`, `dim_change` (`sun.sun` horizon transitions or `dim_entity`, including recovery from `unavailable`/`unknown`), `ha_start` (`homeassistant` `start` and `automation_reloaded`), `device_back` (`online_entity` turning `on`, or either light returning from `unavailable`/`unknown`), `manual_change` (state or `brightness` attribute held for `manual_grace`, ignoring `rgb_color` updates and `unavailable`/`unknown`), `override_off`, `blocker_released`, and manual runs.
- **Loop avoidance & mode (`mode: restart`):** A top-level condition lets `manual_change` run only when the triggering light is still off target, so the blueprint's own writes never trigger a follow-up run. `mode: restart` ensures a newer event replaces any older run and recomputes desired state from `now()`.
- **Boot/connect settle (`boot_settle`, default `20 s`):** Waits until `online_entity` (or both lights when omitted) has been available for `boot_settle`, computed from `last_changed` so a restarted run does not extend the wait. If the online sensor is `off`/`unavailable`/`unknown` or either light is `unavailable`/`unknown`, the run stops cleanly as a no-op.
- **Firmware night mode (`night_mode_select`, optional):** When set, reconcile switches it to `Off` if it is not already `Off` (skipped if unavailable or lacking an `Off` option).
- **Verify and retry:** Records every sent command (`select.select_option`, `light.turn_off`, `light.turn_on`) with its pre-write state/brightness, waits up to `5 s` (exiting early if all writes took), and re-sends only writes whose pre-write power state and brightness are unchanged since the send (ignoring colour/effect updates) and still off target, up to `4` sends `60 s` apart. Drops entries whose target changed, controls blocked, entity went offline, or dim source became unavailable outside the off window, and logs one `system_log.write` warning (`logger: blueprints.halo_display_sync`) if anything remains off target after the last send. A half-taken write (e.g. turns on at the wrong brightness) is treated as an external change and left for the next `manual_change` to correct.
- **Controls (priority order):**
  1. `automation_override` ON → automation does nothing at all; reconciles when turned OFF (`on` → `off`).
  2. `blocking_entities` (any ON) → holds all commands; reconciles when the last blocker turns OFF.
  3. `extra_conditions` → user conditions checked before acting.

## Standards Notes (`Should` omissions)

- **No helper overrides for schedule times or levels:** Static inputs are used in `v1.0.0` so each device instance is self-contained; helper overrides (`*_helper`) are deferred to a later minor release.
- **No `respect_others` (`context.parent_id`) toggle:** Correcting external or manual changes back to the schedule is the purpose of this blueprint; use `automation_override` or `blocking_entities` to pause sync temporarily.

## Key Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `ring_light` | `entity` (`light`) | required | LED ring light entity |
| `screen_light` | `entity` (`light`) | required | Display backlight light entity |
| `online_entity` | `entity` (`binary_sensor`) | `[]` | Optional device online sensor for `device_back` and `boot_settle` |
| `night_mode_select` | `entity` (`select`) | `[]` | Optional firmware night mode select kept at `Off` |
| `off_start` | `time` | `"00:00:00"` | Off window start time (`== off_end` disables off window) |
| `off_end` | `time` | `"06:00:00"` | Off window end time |
| `dim_enabled` | `boolean` | `true` | Enable dim levels during the dim period |
| `dim_entity` | `entity` (`binary_sensor`) | `[]` | Optional dim-period sensor (`sun.sun` `below_horizon` when empty) |
| `day_screen_pct` | `number` (`1–100`, `%`) | `100` | Day screen brightness % |
| `day_ring_pct` | `number` (`1–100`, `%`) | `50` | Day ring brightness % |
| `dim_screen_pct` | `number` (`1–100`, `%`) | `15` | Dim screen brightness % |
| `dim_ring_pct` | `number` (`1–100`, `%`) | `10` | Dim ring brightness % |
| `manual_grace` | `number` (`0–300`, `s`) | `10` | Hold duration before correcting manual changes |
| `boot_settle` | `number` (`0–120`, `s`) | `20` | Minimum availability age before acting |
| `tolerance_pct` | `number` (`0–15`, `%`) | `2` | Brightness tolerance band (`±%`) |
| `automation_override` | `entity` (`input_boolean`) | `[]` | Optional full pause override |
| `blocking_entities` | `entity` (`input_boolean` / `binary_sensor`, multiple) | `[]` | Optional blockers holding all commands |
| `extra_conditions` | `condition` | `[]` | Optional extra conditions |

## Setup

1. Install `blueprints/automation/halo_display_sync/v1/halo_display_sync.yaml` (`min_version: 2026.12.1`).
2. Create one automation instance per display device and select `ring_light` and `screen_light` (plus `online_entity` and `night_mode_select` if available).
3. Adjust off window times and day/dim percentages as needed, and optionally attach `automation_override` and `blocking_entities`.
4. Test with **Run actions** and inspect the automation trace.
