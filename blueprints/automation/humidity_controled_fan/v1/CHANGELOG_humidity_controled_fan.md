# CHANGELOG — humidity_controled_fan

All notable changes to `humidity_controled_fan.yaml` are documented here.
Versioning follows [Semantic Versioning](https://semver.org/).

For changes to the companion package template and generator script,
see the sections at the bottom of this file.

---

## [1.2.0] — 2026-12-21 — Manual-On Ownership Tracking & Manual Runtime Cap (#98)

### Added
- **Optional ownership tracking (`owner_tag`, `claim_if_already_on`):**
  - `owner_tag` (`input_boolean`, default `""`): tracks whether this
    automation turned the fan ON. Set **before** `homeassistant.turn_on` in
    both the `turn_on` and `ha_start` turn-on paths so the subsequent `fan_on`
    transition sees an owned fan under `mode: restart`.
  - **Confirmation wait & ownership rollback:** When `owner_tag` is set, both
    automatic turn-on paths cycle a stale `on` tag `off` → `on` first (so
    `owner_tag` is written with the current run's context), call
    `homeassistant.turn_on`, and wait up to 30 s (`wait_template`,
    `continue_on_timeout: true`) for `fan_entity` to report `on`, rolling
    `owner_tag` back `off` if it does not.
  - **Context-based ownership attribution (`fan_on`):** `fan_on` is enabled
    whenever `owner_tag` is set (requires `from: "off"` → `"on"`). A start is
    owned only when `owner_tag` is `on` and `trigger.to_state.context.id`
    matches `states[owner_tag].context.id` (positive attribution within Home
    Assistant's ~5 s entity context window). Any unattributed start — a stale
    `on` tag from another run, a late report beyond the ~5 s window, a
    user/UI call, or a device that does not propagate the command context — is
    treated as manual (`owner_tag` cleared `off` and `manual_cap_timer`
    started if enabled).
  - When `owner_tag` is set, `turn_off`, `failsafe`, and `ha_start` turn-OFF
    correction only run when `owner_tag` is `on` — keeping manually started
    fans running through humidity drops and template reloads.
  - A `fan_off` trigger (`not_from: [unknown, unavailable]` → `"off"`) clears
    `owner_tag` and cancels `manual_cap_timer` when the fan turns `off`.
  - `claim_if_already_on` (`boolean`, default `false`): when `false`, a fan
    that is already `on` when `turn_on` fires remains manual (`owner_tag`
    stays `off`). When `true`, `turn_on` sets `owner_tag` without calling
    `homeassistant.turn_on` again.
- **Optional manual runtime cap (`manual_max_run_minutes`, `manual_cap_timer`):**
  - `manual_max_run_minutes` (`number` `0`–`1440`, default `0` = disabled):
    maximum runtime in minutes for a manually started fan.
  - `manual_cap_timer` (`timer` with `restore: true`, default `""`): survives
    HA restarts and automation reloads.
  - `fan_on` starts (or restarts) `manual_cap_timer` for
    `manual_max_run_minutes` only on a real `off` → `on` transition that is not
    an owned start (`unavailable`/`unknown` → `on` reconnects do not trigger
    `fan_on` and preserve any active restored timer).
  - `manual_cap_done` (`timer.finished`) turns the fan `off` if it is still
    `on` and `owner_tag` is not `on`.
  - `ha_start` (after the 30-second settling delay) reconciles stale state if
    the fan settled `off` (clears an `on` `owner_tag` and cancels an `active`
    `manual_cap_timer`), and starts `manual_cap_timer` for the full cap when
    the fan is `on`, `owner_tag` is not `on`, and the timer is `idle` (an
    `active` restored timer is left running).

### Backward compatibility
- Leaving `owner_tag` empty (`""`) preserves exact `1.1.3` behaviour; the new
  `fan_on`, `fan_off`, and `manual_cap_done` triggers are disabled and
  `manual_max_run_minutes` / `manual_cap_timer` / `claim_if_already_on` have no
  effect.

### Known limits
- With `owner_tag`, ownership is proven by the Home Assistant context of the
  fan's `off` → `on` change. If the automatic turn-on command is dropped and
  someone switches the fan on at the device within about 5 s, Home Assistant
  may give that change the automation's context (the entity keeps the calling
  context for about 5 s and some integrations, e.g. Z-Wave JS, report device
  updates without their own origin). That start is then treated as automatic
  and can be turned off by the humidity logic instead of the manual cap. Later
  presses are treated as manual.

---

## [1.1.3] — 2026-12-10 — Minimum Home Assistant 2026.12.1 (#56)

- Minimum Home Assistant version raised to 2026.12.1 (`min_version`). No behaviour change.

---

## [1.1.2] — 2026-12-08

### Fixed
- **Fixed `_in_night_window` boolean fallback branch (#32):** replaced bare
  `false` with `{{ false }}` when night mode is disabled so Home Assistant
  parses `_in_night_window` as native boolean `False` instead of the truthy
  string `'false'` (which caused `{{ not _in_night_window }}` to evaluate
  `False` and block `turn_on` when night mode was off).

---

## [1.1.1] — Unreleased

### Added
- **`suppress_turn_on_after_sensor_restore` input** (boolean, default `true`).
  Prevents the fan from turning on when the delta sensor just transitioned from
  `unknown` or `unavailable` — which occurs on HA restart or sensor reconnect.
  Uses `trigger.from_state.state` to detect this condition at trigger-fire time.
  Disable if you want the fan to respond immediately when a sensor reconnects
  and humidity is already elevated. Fixes the reported behavior of fans turning
  on unexpectedly after HA restarts.

### Fixed
- **`min_version` raised from `2023.4.0` to `2024.4.0`** — blueprint uses
  plural `triggers:`/`actions:` syntax which requires HA 2024.4+. Previous
  value incorrectly claimed compatibility with versions that reject this YAML.
  (Issue #2)

### Changed
- `description` field updated to reference `CHANGELOG_humidity_controled_fan.md`
  instead of `CHANGELOG.md`. (Issue #3)

### Retracted (was listed as Issue #1 — not a bug)
- ~~`ha_start` turn-off correction skipped when `ha_start_allow_turn_on: true`~~
  — on closer review the `else` block is reachable whenever condition 2 (delta
  above on_threshold) or condition 3 (fan off) fails. The only scenario where
  `else` is not reached is when all three conditions pass simultaneously, which
  is the correct turn-on path. No code change needed.

---

## [1.1.0] — 2026-03-10

### Added
- **Night mode** (`night_mode_enabled`, `night_start`, `night_end`).
  When enabled, the fan will not turn ON during the configured quiet window.
  The fan can still turn OFF during night hours — this is intentional, because
  if a shower ran right before the window started you want the fan to finish
  clearing the room rather than get stuck on until morning.
  Supports overnight spans (e.g. 22:00 → 07:00) via the standard
  `s <= e` / `s > e` comparison pattern.

- **HA restart guard** (`ha_start_allow_turn_on`).
  The `ha_start` branch previously could turn the fan ON if humidity was
  already elevated at restart time. This is now disabled by default — only a
  turn-OFF correction fires automatically. Set `ha_start_allow_turn_on: true`
  to restore the previous behaviour. Night mode is respected even when
  `ha_start_allow_turn_on` is enabled.

### Implementation notes
- Added top-level `variables:` block to capture blueprint boolean/time inputs
  under readable names (`_night_mode`, `_night_start`, `_night_end`,
  `_ha_start_allow_turn_on`). These are plain scalar captures — no `now()`
  calls — so they are safe at automation-load scope.
- `_in_night_window` is computed as an **action-step variable** (first step
  in `actions:`) so `now()` is always evaluated fresh per run, not once at
  load time.
- The `ha_start` branch **re-evaluates the night window inline** (after the
  30-second settling delay) via a template condition rather than relying on
  the earlier `_in_night_window` value. This ensures a restart at e.g. 21:59
  that takes 30 seconds to settle cannot accidentally turn the fan on at 22:00.

---

## [1.0.2] — 2026-02-26

### Fixed
- **Removed duplicate condition in `turn_off` branch.** The branch previously
  checked `state: "on"` twice — once bare and once with `for: seconds:
  min_run_seconds`. The bare check was entirely redundant (the timed check
  already implies the current state) and has been removed.

### Changed
- **Lowered `min_version` from `2026.3.0` to `2023.4.0`.** The features used
  (trigger `id:`, `choose:`, `numeric_state`, `homeassistant` trigger) have
  been stable since early 2023. The previous value was a future release date
  that blocked installation on all current HA versions.
- **Changed `mode` from `single` to `restart`.** Because each action sequence
  is a single, near-instantaneous service call, `restart` is strictly safer —
  a new trigger will always be acted on rather than silently dropped if the
  automation happened to be mid-run.

### Added
- **`ha_start` trigger (`homeassistant: event: start`).** On HA restart,
  the automation now re-evaluates current conditions after a 30-second settling
  delay and turns the fan on or off as appropriate. This prevents the fan from
  being stuck in the wrong state until the next humidity change.

### Documentation
- Added `description:` fields to `on_for_seconds`, `off_for_seconds`,
  `min_run_seconds`, and `max_run_seconds` inputs explaining the purpose of
  each debounce/guard parameter.

---

## [1.0.1] — Initial tracked version

- Core turn-on / turn-off / failsafe / ha_start logic established.
- `mode: single`, `max_exceeded: silent`.

---

---

# Companion file changelogs

## humidity_controled_fan_package_template.yaml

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
- **Added baseline seed guard.** `prev` now reads `this.state | float(none)`
  and seeds to `cur` whenever `this.state` is not a number or is outside
  `0 < p <= 100`. Prevents a `0.0` or out-of-range baseline from staying frozen
  under `big_rise_freeze`.
- **Added clamp guard.** If `clamp_max <= clamp_min`, both fall back to the
  built-in clamp defaults (`0` and `100`).

#### Documentation
- Documented the built-in default values table (and the requirement to set each
  helper to its listed default after the first reload if opting in to
  `tuning_helpers`), plus the sustained-rise freeze known limitation.

### v1.1 — 2026-02-26

#### Fixed
- **Added `# --- BEGIN tuning_helpers ---` / `# --- END tuning_helpers ---`
  block markers** around the `input_boolean` and `input_number` sections.
  Previously the `--no-tuning-helpers` flag in the generator had no effect
  because the template contained no markers for it to act on — the helper
  entities were always emitted. The flag now correctly omits them. The baseline
  sensor Jinja2 logic is unaffected; it already falls back to hardcoded
  defaults when the helpers are absent.

#### Documentation
- Added version comment (`v1.1`) and a block-marker reference at the top of
  the file.

---

## generate_humidity_packages_templated.py

### v1.1.0 — 2026-02-26

#### Added
- **`__version__ = "1.1.0"`** module-level constant.
- **`--version` CLI flag** that prints the version string and exits.

#### Changed
- **`--no-tuning-helpers` now works as documented.** The corresponding template
  (`room_humidity_baseline_delta_package_template.yaml` v1.1) now contains the
  required `# --- BEGIN/END tuning_helpers ---` markers. Updated the flag's
  help text to describe this dependency explicitly.
- Improved `argparse` setup: added `formatter_class=RawDescriptionHelpFormatter`
  so the module docstring is preserved when `--help` is invoked.
- Minor style: extracted long string literals in `argparse` calls to improve
  readability; no behaviour changes.
