# README — lux_sensor_sync v1

**Blueprint:** `lux_sensor_sync.yaml`
**Version:** 1.1.1 (see `CHANGELOG_lux_sensor_sync.md`)
**Domain:** automation
**Path:** `blueprints/automation/lux_sensor_sync/v1/lux_sensor_sync.yaml`
**Author:** asucrews
**Min HA version:** 2026.12.1

---

## Overview

Infers whether a light is on or off using a **lux delta sensor**:

> **delta = max(lux − adaptive_baseline, 0)**

The delta represents "how far above ambient" the current lux reading is.
Because the baseline adapts to environmental conditions (blinds, time of day,
cloud cover), absolute lux thresholds are never needed.

Designed for lights that **cannot be controlled directly by Home Assistant**:
fan-mounted lights, switched outlets on dumb switches, relay-only circuits.
Writes inferred state to an `input_boolean`. WITB+ Actions `light_gating_entity`
accepts only a `binary_sensor`, so it cannot select this `input_boolean` directly;
expose it through a template `binary_sensor` first (for example one that mirrors
`input_boolean.<room_slug>_fan_light_inferred`).

---

## How It Works

### Inference logic

| Condition | Action |
|---|---|
| Delta above `on_threshold` (strictly) for `on_for_seconds` | Set `light_boolean` → `on` |
| Delta below `off_threshold` (strictly) for `off_for_seconds` | Set `light_boolean` → `off` |

### Sensor restore suppression

By default (`suppress_infer_on_after_sensor_restore: true`), infer-ON is
suppressed when the sensor just transitioned from `unknown` or `unavailable`.
This prevents the boolean from incorrectly flipping ON after HA restarts or
sensor reconnects. The `ha_start` branch handles startup correction
independently via a 30-second settling delay.

### Startup sync

On every HA restart the blueprint waits 30 seconds for sensors to restore,
then corrects the `light_boolean` against current delta:
- If delta is above `on_threshold` and boolean is `off` → set boolean `on`.
- If delta is below `off_threshold` and boolean is `on` → set boolean `off`.

---

## Inputs

### Required

| Input | Domain | Description |
|---|---|---|
| `delta_sensor` | `sensor` | Lux above ambient baseline in lx. Produced by companion package template. |
| `light_boolean` | `input_boolean` | Output boolean tracking inferred light state. Not directly bindable to WITB+ Actions `light_gating_entity` (binary_sensor only); wrap it in a template binary sensor. |

### Thresholds and timing

| Input | Default | Description |
|---|---|---|
| `on_threshold` | `40 lx` | Infer ON when delta rises above this value |
| `on_for_seconds` | `10 s` | Delta must stay above threshold for this long before inferring ON |
| `off_threshold` | `15 lx` | Infer OFF when delta falls below this value |
| `off_for_seconds` | `15 s` | Delta must stay below threshold for this long before inferring OFF |

### Behavior

| Input | Default | Description |
|---|---|---|
| `suppress_infer_on_after_sensor_restore` | `true` | Suppress infer-ON when sensor just restored from `unknown`/`unavailable` |

---

## Architecture notes

- **`mode: restart`** — latest trigger always wins. A lux event during the
  startup delay cancels the startup sync and applies the new state immediately.
- **No variables block needed** — `!input` values are consumed directly in
  `numeric_state` and `state` conditions. No Jinja2 computation required.
- **Hysteresis band** — `on_threshold` must be set higher than `off_threshold`
  to create a stable hysteresis band. Recommended minimum gap: 10–20 lx.
  Inverted thresholds cause boolean oscillation.
- **Infer-OFF is never suppressed** — turning the boolean off is always the
  safe direction. Sensor restore suppression applies only to infer-ON.

---

## Known limitations

- **Sustained lux rise above `big_rise_freeze` keeps baseline frozen** — in
  `lux_sensor_sync_package_template.yaml`, a lux jump `>= big_rise_freeze`
  (default `50.0 lx`) freezes the baseline. If ambient lux rises by that amount
  and never falls back down, the baseline stays frozen and the delta remains
  elevated (the inferred light boolean stays `on` until ambient drops or the
  consuming automation's own failsafe handles it).
- **Repairing a baseline stuck at `0` from the zero-helper bug** — `0.0 lx` is a
  valid dark-room baseline, so v1.2 does not reset a `0` baseline when lux
  rises. On an install with a baseline already stuck at `0` from uninitialized
  helpers (`clamp_max = 0`), **after** loading v1.2 with the old tuning helpers
  removed or set to their defaults, repair it once by setting the baseline
  entity's state to the current lux reading in **Developer Tools > States** (the
  next update uses it as `prev`). Without that manual seed, a `0` baseline
  while the room sits at a steady reading more than `settle_band` (default
  `10.0 lx`) above `0` stays at `0` indefinitely — automatic recovery only
  happens through small gradual changes within the settle band.
- **Sensor reconnect may delay infer-ON** (`suppress_infer_on_after_sensor_restore: true`)
  — if the sensor drops to unavailable mid-session and reconnects with delta
  above threshold, the first trigger fire is suppressed. Infer-ON proceeds
  normally after the sensor makes another state change. Disable the input if
  this is a concern.
- **Threshold inversion not validated** — the blueprint does not check that
  `on_threshold > off_threshold` at load time. Misconfiguration causes
  oscillation. See `rules_lux_sensor_sync.md` rule 16.

---

## Companion files

| File | Purpose |
|---|---|
| `lux_sensor_sync_package_template.yaml` | Generates adaptive lux baseline + delta sensors per room |
| `CHANGELOG_lux_sensor_sync.md` | Version history for blueprint and companion files |
| `rules_lux_sensor_sync.md` | Behavioral rules and invariants |
| `use_cases_lux_sensor_sync.md` | Supported use cases with pass/fail outcomes |

### Generating companion packages

```bash
python3 blueprints/generate_witb_packages_templated.py \
  --config lux_rooms.yaml \
  --key-suffix _lux \
  --template blueprints/automation/lux_sensor_sync/v1/lux_sensor_sync_package_template.yaml \
  --out packages/lux
```

This writes `packages/lux/<slug>.yaml` with `sensor.<slug>_lux_baseline` and
`sensor.<slug>_lux_delta` (bind the delta to `delta_sensor`). The package does
not create the inferred-light `input_boolean`; create it yourself.

The generator requires one additional token substitution beyond `room_slug`
and `Room Friendly Name`. Set it in the config file (`lux_rooms.yaml`) under the
room's `tokens:`:

| Token | Example | Description |
|---|---|---|
| `__LUX_SENSOR__` | `sensor.master_bedroom_motion_illuminance` | Physical lux sensor entity ID |

The light boolean follows the naming convention
`input_boolean.<room_slug>_fan_light_inferred`, and the normal `room_slug` pass
substitutes it, so it needs no custom token.

By default, the `tuning_helpers` block is omitted and the baseline/delta
templates use built-in defaults (tune by editing the YAML fallbacks). Since
v1.3, helper entity IDs live in opt-in `variables:` blocks, so an omitted
`tuning_helpers` block leaves no helper entity references in the generated
package and unknown-entity checks stay clean. Pass `--tuning-helpers` to
include the `input_boolean` and `input_number` tuning entities (deprecated
`--no-tuning-helpers` is accepted as a no-op).

### Deployment note on `template:` syntax

The trigger-based baseline sensor in this template uses a top-level `template:`
block, like the other package templates in this repo. If your setup does not
pick it up from a package, move the `template:` block into `configuration.yaml`
or a dedicated include file.

---

## Baseline package tuning helpers

The template uses these built-in fallback defaults when `tuning_helpers` is
omitted. If you opt in with `--tuning-helpers`, `initial` is intentionally not
set (so HA restores user-tuned values across restarts), which causes newly
created helpers to start at `off` / `0`. **After the first reload, set every
helper to its listed default** so `clamp_max = 0` and `alpha = 0` do not freeze
the baseline at `0`.

| Helper | Default | Purpose |
|---|---|---|
| `room_slug_lux_freeze_while_light_on` | `on` | Hold baseline when light is inferred on |
| `room_slug_lux_big_rise_freeze` | `50.0 lx` | Rise ≥ this freezes the baseline for one cycle |
| `room_slug_lux_settle_band` | `10.0 lx` | Small creep within this band follows at `alpha_up` |
| `room_slug_lux_alpha_up` | `0.01` | How fast baseline tracks upward ambient changes |
| `room_slug_lux_alpha_down` | `0.15` | How fast baseline tracks downward ambient changes |
| `room_slug_lux_clamp_min` | `0 lx` | Clamp raw lux below this to this value |
| `room_slug_lux_clamp_max` | `10000 lx` | Clamp raw lux above this to this value |
| `room_slug_lux_delta_floor` | `0 lx` | Minimum reported delta (prevents negative values) |

---

## Recommended starting values

| Input | Value | Notes |
|---|---|---|
| `on_threshold` | `40 lx` | Well above sensor noise, below dimmest light contribution |
| `on_for_seconds` | `10 s` | Light switches are near-instantaneous |
| `off_threshold` | `15 lx` | Creates a 25 lx hysteresis band |
| `off_for_seconds` | `15 s` | Absorbs brief dips while light is still on |
| `alpha_up` | `0.01` | Very slow upward drift to avoid chasing light-on levels |
| `alpha_down` | `0.15` | Tracks blinds and sunset reasonably fast |
| `big_rise_freeze` | `50 lx` | Must be lower than the dimmest light's lux contribution |
| `settle_band` | `10 lx` | Absorbs small ambient creep |

For a dim nightlight or lamp, lower `on_threshold` to 15–20 lx and
`big_rise_freeze` to 20 lx.
