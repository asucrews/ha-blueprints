# CHANGELOG — lux_sensor_sync

All notable changes to `lux_sensor_sync.yaml` are documented here.
Versioning follows [Semantic Versioning](https://semver.org/).

For changes to the companion package template, see the section at the
bottom of this file.

---

## [1.1.1] — 2026-12-10 — Minimum Home Assistant 2026.12.1 (#56)

- Minimum Home Assistant version raised to 2026.12.1 (`min_version`). No behaviour change.

---

## [1.1.0] — Unreleased

### Added
- **`suppress_infer_on_after_sensor_restore` input** (boolean, default `true`).
  Prevents the light from being incorrectly inferred ON when the delta sensor
  just transitioned from `unknown` or `unavailable` — which occurs on HA
  restart or sensor reconnect. Uses `trigger.from_state.state` to detect this
  condition at trigger-fire time. The `ha_start` branch handles startup
  correction via its own 30-second settling delay. Disable if you want
  infer-ON to proceed immediately when a sensor reconnects and delta is
  already above threshold.
- **Input grouping** — inputs reorganized into `required_entities` and
  `optional_settings` sections with `icon` fields for consistency with
  other blueprints in this repo. (Issue #4)

### Fixed
- **`min_version` raised from `2023.4.0` to `2024.4.0`** — blueprint uses
  plural `triggers:`/`actions:` syntax which requires HA 2024.4+. Previous
  value incorrectly claimed compatibility with versions that reject this YAML.
  (Issue #1)

### Changed
- `description` field updated to reference `CHANGELOG_lux_sensor_sync.md`
  instead of `CHANGELOG.md`. (Issue #3)
- Version bumped to `1.1.0` in blueprint `name` field.

---

## [1.0.0] — 2026-03-09

### Initial release

- Infers light on/off state from a lux delta sensor for lights that cannot be
  directly controlled by Home Assistant (fan-mounted lights, dumb switches, etc.).
- Writes inferred state to an `input_boolean` for consumption by other
  automations (e.g. WITB+ Actions `light_gating_entity`).
- Trigger-based: fires on `numeric_state` crossing configurable `on_threshold`
  and `off_threshold` with independent debounce timers (`on_for_seconds`,
  `off_for_seconds`).
- Both conditions guard against redundant actions (only turns on if currently
  off, only turns off if currently on).
- `ha_start` trigger re-evaluates state after a 30 s settling delay on HA
  restart so the boolean does not drift until the next lux change.
- `mode: restart` ensures a new trigger is always acted on rather than dropped
  if the automation is mid-run.

---

---

# Companion file changelog

## lux_sensor_sync_package_template.yaml

### v1.3 — 2026-12-03

#### Changed
- **Moved tuning helper entity IDs into opt-in `variables:` blocks (`t_freeze`, `t_big_rise`, `t_band`, `t_a_up`, `t_a_dn`, `t_cmin`, `t_cmax`, `t_floor`).**
  Each sensor template now guards those lookups with `is defined` and falls back directly to the built-in default when the variable is absent. An omitted `tuning_helpers` block (the default) now leaves no `input_number.*` or freeze `input_boolean.*` references anywhere in the generated package, so unknown-entity checks stay clean.

### v1.2 — 2026-12-03

#### Changed
- **Made `tuning_helpers` opt-in (`# --- BEGIN tuning_helpers (opt-in) ---`).**
  The generator now omits the `input_boolean` and `input_number` tuning helpers
  by default so rooms use the built-in template defaults (`--tuning-helpers`
  opts in; `--no-tuning-helpers` is kept as a deprecated no-op). Because helpers
  in this repo do not set `initial`, newly created helpers start at `off` / `0`,
  which previously set `clamp_max = 0` and `alpha_up/down = 0` and froze the
  baseline at `0`.

#### Fixed
- **Added baseline seed guard.** Because `0` lx is a valid dark-room reading,
  `prev` reads `this.state | float(none)` and keeps `p` only when
  `p is not none and 0 <= p <= cmax` (effective clamp max); `none`, `< 0`,
  `> cmax`, or `nan` seed to `cur`, while genuine `0` is kept.
- **Added clamp guard.** If `clamp_max <= clamp_min`, both fall back to the
  built-in clamp defaults (`0` and `10000`).

#### Documentation
- Documented the post-reload helper initialization requirement if opting in to
  `tuning_helpers`, the sustained-rise freeze known limitation, and the one-time
  **Developer Tools > States** repair note for baselines already stuck at `0`
  from the zero-helper bug (apply after loading v1.2 with old helpers removed
  or set to defaults; a `0` baseline under a steady reading more than
  `settle_band` above `0` stays at `0` indefinitely and only recovers through
  small gradual changes).

### v1.0 — 2026-03-09

#### Initial release

- Adaptive exponential-weighted-average (EWA) lux baseline sensor
  (`sensor.room_slug_lux_baseline`) implemented as a trigger-based template
  sensor. Fires on every lux state change and every 5 minutes.
- Baseline freeze logic:
  - **Freeze while light on**: when `input_boolean.room_slug_lux_freeze_while_light_on`
    is `on` and the inferred light boolean (`input_boolean.room_slug_fan_light_inferred`) is `on`, the
    baseline holds its previous value. Prevents the baseline from chasing the
    light-on level and eroding the delta signal over time.
  - **Big rise freeze**: a sudden lux jump ≥ `big_rise_freeze` threshold freezes
    the baseline for one cycle, letting the cause be identified before the
    baseline reacts. Defaults to 50 lx.
  - **Ambient fall** (cur ≤ prev): baseline follows downward at `alpha_down`
    (default 0.15). Tracks blinds closing and sunset reasonably quickly.
  - **Small ambient creep** (rise < `settle_band`): follows at `alpha_up`
    (default 0.01). Very slow upward tracking to handle gradual sunrise
    without drifting into light-on territory.
  - **Rise above band but below big_rise**: baseline holds. Lets ambiguous
    mid-range rises settle before committing.
- Lux delta sensor (`sensor.room_slug_lux_delta`): `max(lux − baseline, 0)`,
  floored at `input_number.room_slug_lux_delta_floor` (default 0 lx).
- Tuning helpers block (`# --- BEGIN/END tuning_helpers ---`) with
  `input_boolean` and seven `input_number` entities. Omit with
  `--no-tuning-helpers` in the package generator. Baseline logic falls back
  to hardcoded defaults when helpers are absent.
- Placeholder `binary_sensor` block included to satisfy HA package
  `!include_dir_merge_named` requirements. See README for deployment notes.
