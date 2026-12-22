# README — humidity_controled_fan v1

**Blueprint:** `humidity_controled_fan.yaml`
**Version:** 1.2.0 (see `CHANGELOG_humidity_controled_fan.md`)
**Domain:** automation
**Path:** `blueprints/automation/humidity_controled_fan/v1/humidity_controled_fan.yaml`
**Author:** asucrews
**Min HA version:** 2026.12.1

---

## Overview

Controls a bathroom exhaust fan using a humidity delta sensor. The delta
represents how far above its adaptive baseline the current humidity is —
a much more reliable signal than a fixed RH threshold across seasons.

The blueprint does **not** compute the baseline or delta itself. It expects
a pre-built delta sensor (typically generated via
`humidity_controled_fan_package_template.yaml`).

---

## How It Works

### Core control loop

| Condition | Action |
|---|---|
| Delta >= `on_threshold` for `on_for_seconds` | Turn fan ON |
| Delta <= `off_threshold` for `off_for_seconds` AND fan on >= `min_run_seconds` | Turn fan OFF |
| Fan on for `max_run_seconds` (owned fans when `owner_tag` is set) | Turn fan OFF (failsafe) |
| Fan turns `on` from `off` (stale or unowned) with cap enabled | Clear any stale `owner_tag`; start `manual_cap_timer` for `manual_max_run_minutes` |
| `manual_cap_timer` finishes with fan `on` and `owner_tag` off | Turn fan OFF |
| Fan turns `off` (not from `unknown`/`unavailable`, when `owner_tag` is set) | Clear `owner_tag` and cancel `manual_cap_timer` |

### Manual-on ownership & runtime cap (optional)

By default (`owner_tag` empty), the blueprint behaves identically to v1.1.3 and
treats every fan run the same regardless of who started it.

When `owner_tag` (`input_boolean`) is configured:
- **Ownership separation & confirmed start:** The automation turns `owner_tag`
  ON right before calling `homeassistant.turn_on` (cycling a stale `on` tag
  `off` → `on` first so `owner_tag` carries the current run's context), then
  waits up to 30 seconds for `fan_entity` to report `on` and rolls `owner_tag`
  back `off` if the turn-on is dropped. `turn_off`, `failsafe`, and `ha_start`
  turn-OFF correction only turn the fan off when `owner_tag` is `on`, so a fan
  turned on manually (wall switch, dashboard, group) is left alone.
- **Context-based attribution on `fan_on`:** `fan_on` is enabled whenever
  `owner_tag` is set (on `off` → `on` transitions). A start is treated as owned
  only when `owner_tag` is `on` and `trigger.to_state.context.id` matches
  `states[owner_tag].context.id`. Because Home Assistant attaches the calling
  context to a device state write made within ~5 seconds of the service call,
  the fan must report `on` within that ~5-second window; anything else (an
  older `on` tag, a late report, a user/UI call, or a device that does not
  report the command context) is treated as manual (`owner_tag` cleared `off`
  and `manual_cap_timer` started if configured).
- **No accidental takeover (`claim_if_already_on: false`, default):** If the
  fan is already `on` when humidity crosses `on_threshold`, it remains manual.
  Set `claim_if_already_on: true` if you want high humidity to claim ownership
  (sets `owner_tag` ON without calling `turn_on`).
- **Manual runtime cap (`manual_max_run_minutes` + `manual_cap_timer`):**
  Starts `manual_cap_timer` only on a real `off` → `on` manual transition
  (restarting any leftover active timer for the full cap) and turns the fan off
  when the timer finishes.
  - **Reconnect safety:** Because `fan_on` requires `from: "off"` and `fan_off`
    ignores `from` `unknown`/`unavailable`, device reconnects (`unavailable` →
    `on` or `off`) do not restart an active restored cap timer or abort
    `ha_start` startup sync.
  - **Important (`restore: true` required):** Configure the `timer` helper with
    `restore: true` (in YAML or the HA UI helper settings) so a running manual
    cap survives Home Assistant restarts and automation/template reloads.
  - If `manual_max_run_minutes > 0` without `manual_cap_timer` (or without
    `owner_tag`), the manual cap does nothing.
  - If HA restarts while a manual fan is still `on` and the restored timer is
    already `idle` (for example, if `timer.finished` fired during startup
    before automations were listening), `ha_start` restarts the cap timer for
    the full `manual_max_run_minutes`. An `active` restored timer is left
    running.

### Night mode (optional)

When `night_mode_enabled: true`, turn-ON actions are suppressed during the
configured quiet window. Turn-OFF is never suppressed — if a shower ran
just before the window started, the fan must be allowed to finish clearing
the room.

Overnight spans are supported (e.g. `night_start: "22:00:00"`,
`night_end: "07:00:00"`).

### Startup sync

On every HA restart the blueprint waits 30 seconds for sensors to restore,
then reconciles and corrects fan state:
- **Startup reconciliation** — if `fan_entity` settled `off`, any `on`
  `owner_tag` is turned `off` and any `active` `manual_cap_timer` is cancelled
  (covering `on` → `unavailable` → `off` transitions that `fan_off` filters out).
- **Turn-OFF correction** is always active (restricted to owned fans when
  `owner_tag` is set) — if delta is low and fan is on, the fan is turned off.
- **Turn-ON correction** is opt-in via `ha_start_allow_turn_on: true` — if
  delta is high and fan is off, the fan is turned on (cycling/setting
  `owner_tag` first and confirming `fan_entity` reaches `on` within 30 s when
  configured). Night mode is respected.
- **Manual cap recovery** — when `owner_tag` and `manual_cap_timer` are
  configured with `manual_max_run_minutes > 0`, if the fan is `on`,
  `owner_tag` is not `on`, and `manual_cap_timer` is `idle`, the cap timer is
  started for the full `manual_max_run_minutes`.

---

## Inputs

### Entities

| Input | Domain | Description |
|---|---|---|
| `delta_sensor` | `sensor` | Humidity above baseline in % |
| `fan_entity` | `fan`, `switch`, or `light` | Exhaust fan entity to control |
| `owner_tag` | `input_boolean` (optional, default `""`) | Tracks whether this automation turned the fan ON |
| `manual_cap_timer` | `timer` (optional, default `""`) | Timer helper (`restore: true` required) enforcing `manual_max_run_minutes` |

### Thresholds and timing

| Input | Default | Description |
|---|---|---|
| `on_threshold` | `8%` | Turn ON when delta reaches this value |
| `on_for_seconds` | `120 s` | Delta must stay above threshold for this long before turning on |
| `off_threshold` | `3%` | Turn OFF when delta drops to this value |
| `off_for_seconds` | `600 s` | Delta must stay below threshold for this long before turning off |

### Run limits

| Input | Default | Description |
|---|---|---|
| `min_run_seconds` | `300 s` | Minimum ON time before turn-off is allowed |
| `max_run_seconds` | `5400 s` | Failsafe: force-off after this runtime regardless of humidity |
| `claim_if_already_on` | `false` | When `owner_tag` is set, claim an already-ON fan on `turn_on` instead of leaving it manual |
| `manual_max_run_minutes` | `0` | Max runtime (0–1440 min, `0` = disabled) for a manually started fan; requires `owner_tag` and `manual_cap_timer` |

### Night mode and restart

| Input | Default | Description |
|---|---|---|
| `night_mode_enabled` | `false` | Enables quiet window suppression of turn-on |
| `night_start` | `22:00:00` | Start of quiet window |
| `night_end` | `07:00:00` | End of quiet window (overnight spans supported) |
| `ha_start_allow_turn_on` | `false` | Allow startup sync to turn fan ON when humidity is elevated |
| `suppress_turn_on_after_sensor_restore` | `true` | Suppress turn-on when sensor just restored from unknown/unavailable (HA restart or sensor reconnect) |

---

## Architecture notes

- **Two-step `variables:` pattern** — top-level block aliases `!input` boolean
  and time inputs. `_in_night_window` is computed in an action-step variable
  so `now()` is evaluated fresh on every run, not at automation load time.
- **`mode: restart`** — latest trigger always wins. A new humidity event during
  a startup delay cancels the startup sync and applies the new state immediately.
- **Night window re-evaluated after startup delay** — the `ha_start` branch
  re-computes the night window inline after the 30-second settling delay. A
  restart at 21:59 correctly sees the 22:00 window after settling.
- **`homeassistant.turn_on/off`** — used instead of `fan.turn_on/off` or
  `switch.turn_on/off` to support all three allowed entity domains with a
  single service call.

---

## Known limitations

- **Sustained rise above `big_rise_freeze` keeps baseline frozen** — in
  `humidity_controled_fan_package_template.yaml`, a humidity jump
  `>= big_rise_freeze` (default `3.0%`) freezes the baseline. If ambient
  humidity rises by that amount and never falls back down, the baseline stays
  frozen and the delta remains elevated (the fan runs once and stops via
  `max_run_seconds`, with no new crossing until delta drops and rises again).
- **Sensor reconnect mid-shower may delay turn-on (`suppress_turn_on_after_sensor_restore: true`)** —
  if the sensor drops to unavailable during a shower then reconnects, the first
  trigger fire after reconnect is suppressed. Turn-on proceeds normally after
  the sensor makes another state change (which is typical during an active
  shower). Disable `suppress_turn_on_after_sensor_restore` if this is a concern.
- **Devices without command context or >5 s report delay read as manual (`owner_tag`):**
  ownership attribution relies on Home Assistant's ~5-second entity context
  window. If a fan integration reports `on` more than ~5 seconds after
  `homeassistant.turn_on`, or writes state without propagating the command
  context (such as cloud-polling or decoupled optimistic devices), `fan_on`
  treats the start as manual, clears `owner_tag`, and starts `manual_cap_timer`
  if configured.
- **Known limits — physical switch within ~5 s of a dropped automatic turn-on (`owner_tag`):**
  with `owner_tag`, ownership is proven by the Home Assistant context of the
  fan's `off` → `on` change. If the automatic turn-on command is dropped and
  someone switches the fan on at the device within about 5 s, Home Assistant
  may give that change the automation's context (the entity keeps the calling
  context for about 5 s and some integrations, e.g. Z-Wave JS, report device
  updates without their own origin). That start is then treated as automatic
  and can be turned off by the humidity logic instead of the manual cap; later
  presses are treated as manual.
- **Midnight-spanning `on_for_seconds`/`off_for_seconds` not an issue** — these
  use HA's native `for:` duration on `numeric_state` triggers, not time
  comparisons, so no midnight-spanning edge case applies.

---

## Companion files

| File | Purpose |
|---|---|
| `humidity_controled_fan_package_template.yaml` | Generates adaptive baseline + delta sensors per room |
| `CHANGELOG_humidity_controled_fan.md` | Version history for blueprint and companion files |
| `rules_humidity_controled_fan.md` | Behavioral rules and invariants |
| `use_cases_humidity_controled_fan.md` | Supported use cases with pass/fail outcomes |

### Generating companion packages

The template needs the room's humidity sensor and fan as tokens (`__HUMIDITY_SENSOR__`, `__FAN_ENTITY__`), set
under `tokens:` in a rooms config (see `blueprints/README_generate_witb_packages_templated.md`). Use a separate
`--key-suffix` so the package key does not collide with the room's WITB packages:

```bash
python3 blueprints/generate_witb_packages_templated.py \
  --config humidity_rooms.yaml \
  --key-suffix _humidity \
  --template blueprints/automation/humidity_controled_fan/v1/humidity_controled_fan_package_template.yaml \
  --out packages/humidity
```

By default, the `tuning_helpers` block is omitted and the baseline/delta
templates use built-in defaults (tune by editing the YAML fallbacks). Since
v1.3, helper entity IDs live in opt-in `variables:` blocks, so an omitted
`tuning_helpers` block leaves no helper entity references in the generated
package and unknown-entity checks stay clean. Pass `--tuning-helpers` to
include the `input_boolean` and `input_number` tuning entities (deprecated
`--no-tuning-helpers` is accepted as a no-op).

#### Baseline package tuning defaults

The template uses these built-in fallback defaults when `tuning_helpers` is
omitted. If you opt in with `--tuning-helpers`, `initial` is intentionally not
set (so HA restores user-tuned values across restarts), which causes newly
created helpers to start at `off` / `0`. **After the first reload, set every
helper to its listed default** so `clamp_max = 0` and `alpha = 0` do not freeze
the baseline at `0`.

| Helper | Default | Purpose |
|---|---|---|
| `room_slug_humidity_freeze_while_fan_on` | `on` | Hold baseline while the fan is on |
| `room_slug_humidity_big_rise_freeze` | `3.0 %` | Rise ≥ this freezes the baseline for one cycle |
| `room_slug_humidity_settle_band` | `1.0 %` | Small rise within this band follows at `alpha_up` |
| `room_slug_humidity_alpha_up` | `0.05` | How fast baseline tracks upward ambient drift |
| `room_slug_humidity_alpha_down` | `0.25` | How fast baseline tracks downward ambient drift |
| `room_slug_humidity_clamp_min` | `0 %` | Clamp raw humidity below this to this value |
| `room_slug_humidity_clamp_max` | `100 %` | Clamp raw humidity above this to this value |
| `room_slug_humidity_delta_floor` | `0 %` | Minimum reported delta (prevents negative values) |

---

## Recommended starting values

| Parameter | Value | Notes |
|---|---|---|
| `on_threshold` | `8%` | Catches showers without false positives |
| `on_for_seconds` | `120 s` | Ignores brief steam spikes |
| `off_threshold` | `3%` | Low enough to confirm room is dry |
| `off_for_seconds` | `600 s` | Prevents premature shutoff while humidity falls |
| `min_run_seconds` | `300 s` | Fan runs at least 5 minutes per activation |
| `max_run_seconds` | `5400 s` | 90-minute failsafe |
