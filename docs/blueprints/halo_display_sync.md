# Halo Display Sync

Implementation documentation for `halo_display_sync.yaml` (`v1.0.0`).

## Scope

Keeps one display device's LED ring (`ring_light`) and screen backlight (`screen_light`) synchronized with a daily off window (`off_start` to `off_end`) and day/dim brightness levels, reconciles after device reboots or Home Assistant restarts/reloads, keeps an optional firmware night mode select at `Off`, and corrects manual changes after a grace period. Create one automation instance per device.

- **Does:** Turn both lights `off` during the off window, set day or dim `brightness_pct` outside it (`light.turn_on` with `brightness_pct` only), skip lights already within `tolerance_pct`, wait `boot_settle` from `last_changed` before acting, keep `night_mode_select` at `Off`, verify and retry failed writes, and enforce `automation_override`, `blocking_entities`, and `extra_conditions`.
- **Does not:** Modify LED ring `rgb_color` or `effect`, read schedule times/levels from helper entities in `v1.0.0`, or defer to other automations (`respect_others` is intentionally omitted).

## Source

- Blueprint: `blueprints/automation/halo_display_sync/v1/halo_display_sync.yaml`
- Family README: `blueprints/automation/halo_display_sync/README.md`
- Version README: `blueprints/automation/halo_display_sync/v1/README_halo_display_sync_v1.md`
- Changelog: `blueprints/automation/halo_display_sync/v1/CHANGELOG_halo_display_sync.md`
- Runtime test: `tests/halo_display_sync_runtime.py`
- Example: `examples/halo_display_sync/example_halo_display_sync_automation.yaml`

## Min HA Version

`2026.12.1`.

## Inputs

### Devices & Entities

| Input | Type | Default | Purpose |
|---|---|---|---|
| `ring_light` | `entity` (`light`) | required | LED ring light entity (on/off and `brightness_pct` only; colour/effect untouched). |
| `screen_light` | `entity` (`light`) | required | Display backlight light entity (on/off and `brightness_pct`). |
| `online_entity` | `entity` (`binary_sensor`) | `[]` | Optional connectivity sensor; triggers `device_back` when turning `on` and supplies `last_changed` for `boot_settle`. |
| `night_mode_select` | `entity` (`select`) | `[]` | Optional firmware night mode select; kept at `Off` when an `Off` option exists. |

### Schedule & Levels

| Input | Type | Default | Purpose |
|---|---|---|---|
| `off_start` | `time` | `"00:00:00"` | Daily off window start time. Equal to `off_end` disables the off window. |
| `off_end` | `time` | `"06:00:00"` | Daily off window end time (`start > end` crosses midnight). |
| `dim_enabled` | `boolean` | `true` | Enables dim levels during the dim period; when `false`, day levels apply whenever outside the off window. |
| `dim_entity` | `entity` (`binary_sensor`) | `[]` | Optional dim-period binary sensor (`on` = dim). When empty, uses `sun.sun` `below_horizon`. |
| `day_screen_pct` | `number` (`1–100`, `%`) | `100` | Target screen brightness % during the day period. |
| `day_ring_pct` | `number` (`1–100`, `%`) | `50` | Target ring brightness % during the day period. |
| `dim_screen_pct` | `number` (`1–100`, `%`) | `15` | Target screen brightness % during the dim period. |
| `dim_ring_pct` | `number` (`1–100`, `%`) | `10` | Target ring brightness % during the dim period. |

### Timing & Tolerance (optional)

| Input | Type | Default | Purpose |
|---|---|---|---|
| `manual_grace` | `number` (`0–300`, `s`) | `10` | Seconds a manual state or brightness change must hold before being corrected. |
| `boot_settle` | `number` (`0–120`, `s`) | `20` | Minimum seconds `online_entity` (or both lights when omitted) must have been available from `last_changed`. |
| `tolerance_pct` | `number` (`0–15`, `%`) | `2` | Tolerance (`±%`) when comparing `round(brightness / 2.55)` against target percentages. |

### Controls & Gating (optional)

| Input | Type | Default | Purpose |
|---|---|---|---|
| `automation_override` | `entity` (`input_boolean`) | `[]` | When `on`, automation does nothing at all; reconciles when turned `off` (`on` → `off`). |
| `blocking_entities` | `entity` (`input_boolean` / `binary_sensor`, multiple) | `[]` | While any is `on`, all commands are held; reconciles when the last blocker turns `off`. |
| `extra_conditions` | `condition` | `[]` | Optional extra conditions evaluated before acting. |

## Behavior

- **Mode:** `restart` (latest wins). Every run recomputes desired state from `now()`, so a newer event replacing an older run (for example during `boot_settle` or verify retries) always reconciles to the latest schedule state.
- **Triggers:**
  - `off_start` / `off_end`: `time` triggers at `off_start` and `off_end`. If `off_start == off_end`, the off window is disabled (`off_start`/`off_end` stops as a logged no-op; other triggers reconcile day/dim).
  - `dim_change`: `sun.sun` restricted to `to: [below_horizon, above_horizon]` (ignoring elevation/azimuth attribute updates) when `dim_entity` is empty, or `dim_entity` `to: [on, off]` when set; includes recovery from `unavailable`/`unknown`; enabled only when `dim_enabled` is `true`.
  - `ha_start`: `homeassistant` `start` and `automation_reloaded` events.
  - `device_back`: optional `online_entity` `to: "on"`, plus either light transitioning from `[unavailable, unknown]` to a known state.
  - `manual_change`: either light changing state (`not_from`/`not_to` `[unavailable, unknown]`) or `brightness` attribute (`not_from`/`not_to` `[unavailable, unknown, null]`), held `for: manual_grace`. `rgb_color` and `effect` changes never trigger.
  - `override_off` (`automation_override` `on` → `off`) and `blocker_released` (`blocking_entities` `to: "off"`).
  - Manual runs (`Run actions` with no trigger) reconcile desired state while still honoring `automation_override`, `blocking_entities`, and availability guards inside `actions:`.
- **Loop avoidance:** The top-level condition blocks `manual_change` unless the triggering light is still off target, so the blueprint's own writes never trigger a follow-up run.
- **Boot/connect settle:** Computes remaining wait as `max(0, boot_settle - (now - last_changed))` from `online_entity` (or the newest `last_changed` of `ring_light` and `screen_light` when `online_entity` is empty), so restarted runs do not extend the settle window. Any `unavailable`/`unknown` light or `off`/`unavailable`/`unknown` `online_entity` stops immediately as a no-op, and controls/availability/desired state are re-evaluated fresh after the delay.
- **Dim-source guard:** Outside the off window when `dim_enabled` is `true` and the active dim source (`dim_entity` `on`/`off`, or `sun.sun` `above_horizon`/`below_horizon` when empty) is invalid or unavailable, runs stop with `"Dim source unavailable; no-op."` and hold current levels (and `manual_change` stays blocked); inside the off window, both lights still turn `off`.
- **Night mode select & light reconciliation:** If `night_mode_select` is configured, has an `"Off"` option, and is not `"Off"`, calls `select.select_option` (`Off`); otherwise skips it cleanly. Then reconciles `ring_light` and `screen_light` independently, calling `light.turn_off` or `light.turn_on` (`brightness_pct` only) for whichever light is off target.
- **Verify and retry:** Records every sent call with its pre-write power state (`ps`) and brightness (`pb`, `none` when off; option `ps` for select). If any write was sent, waits up to `verify_settle_s` (`5 s`, exiting early if all writes took), then retries only entities whose current power state and brightness still match (`ps`, `pb`) — ignoring colour/effect updates — and are still off target, up to `verify_max_sends` (`4`) sends `verify_interval_s` (`60 s`) apart. Live guards (override, blockers, availability, dim source validity outside the off window, and live target match) are re-checked before each retry; entries whose conditions no longer hold are dropped. If any entity remains off target after the final check, logs one `system_log.write` `warning` (`logger: blueprints.halo_display_sync`).

## Controls Priority

1. **Automation Override (`automation_override` ON):** Automation does nothing; reconciles on `on` → `off`.
2. **Blocking Entities (`blocking_entities`, any ON):** Holds all commands (`select.select_option` and light writes); reconciles when the last blocker clears.
3. **Extra Conditions (`extra_conditions`):** Must pass before acting.

## Setup Order

1. Install `blueprints/automation/halo_display_sync/v1/halo_display_sync.yaml` (`min_version: 2026.12.1`).
2. Create one automation instance per display device.
3. Select `ring_light` and `screen_light`, plus `online_entity` and `night_mode_select` if your device provides them.
4. Configure `off_start`, `off_end`, day/dim percentages, and optional controls (`automation_override`, `blocking_entities`).
5. Trigger **Run actions** once to reconcile immediately and verify `night_mode_select` switches to `Off` in the trace.

## Known Limits (v1.0.0)

- Schedule times and brightness percentages are static inputs (`v1.0.0`); helper overrides are not included.
- `respect_others` is intentionally omitted because correcting manual or external changes back to the schedule is the blueprint's purpose.
- `manual_change` ignores `unavailable`/`unknown` transitions so device reconnects route through `device_back` and `boot_settle`.
- If a write half-takes (for example, turns on at the wrong brightness), verification treats the entity as changed externally and stops retrying; the next `manual_change` corrects it.
- Outside the off window with `dim_enabled` `true`, an unavailable/unknown dim source holds current levels (no writes) until the source recovers.

## Troubleshooting

- **Manual changes revert within ~10 s:** Expected when `manual_grace` is `10 s`. Turn on `automation_override` or a blocking entity to hold manual adjustments temporarily.
- **No action after a device reboot:** Check the trace for `boot_settle` (`online_entity` or lights `unavailable`/`unknown`/`off`), `automation_override`, or `blocking_entities`.
- **Log warning `"Halo Display Sync (...) still not at target after the last send"`:** The named entity did not confirm the target state/brightness after 4 sends (`60 s` apart). Check device connectivity and ESPHome/integration logs.
