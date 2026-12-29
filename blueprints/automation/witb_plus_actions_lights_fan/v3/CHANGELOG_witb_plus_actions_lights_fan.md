# CHANGELOG — WITB+ Actions: Lights + Fan

All notable changes to this blueprint are documented here.  
Format: `[version] — date — summary`, followed by itemized changes.

---

## [3.8.1] — 2026-12-29 — Remove no-op `max_exceeded` (#144)

- Remove no-op `max_exceeded: silent` from `witb_plus_actions_lights_fan.yaml`; it is ignored with `mode: restart`. No behaviour change.

---

## [3.8.0] — 2026-12-23 — Keep a manually switched-off fan off until vacancy (#104)

### Fixed
- **`witb_plus_actions_lights_fan.yaml` 3.8.0:** a fan target switched off by
  hand (an `off` state with no automation parent: a person or a physical
  switch) any time after occupancy starts, or within the new
  `fan_manual_off_window` before it (this covers short occupancy dropouts),
  now stays off until vacancy. Both fan-on paths (`occupied_on` and
  `fan_on_delay_done`) skip the on-delay timer, the turn-on, and the
  `auto_tag_fan` write while the hold is active; a running on-delay timer is
  left to finish and then does nothing, and `occupied_on` with delay 0
  recomputes the hold live just before its Fan ON step so a manual off during
  the light calls still holds. The next entry after vacancy, once the window
  has passed, starts the fan normally.
- New optional input `fan_manual_off_window` (seconds, 0–600, default `60`):
  how long before occupancy starts a manual fan off still counts toward the
  hold. `0` only covers offs since occupancy went on. Always on; there is no
  toggle.
- Known limits (documented in the blueprint description): an automation run
  by a trigger without context (plain time trigger) looks like a manual off;
  a fan coming back from `unavailable` to `off` looks like one too, as does
  an off reported more than about 5 s after the command (a slow device report
  of an automation's own off), and any off in about the window's length after
  a Home Assistant or device-integration restart. Each only skips one
  automatic start.

---

## [3.7.2] — 2026-12-21 — Clear fan ownership tag on confirmed fan-off

### Fixed
- **`witb_plus_actions_lights_fan.yaml` 3.7.2:** Added a `fan_off` trigger
  (covering both `fan_switches` and `fan_entity`, enabled only when
  `auto_tag_fan` and the corresponding fan target are configured) gated in the
  top-level `conditions:` block so it only runs—and only interrupts an
  in-flight run under `mode: restart`—when `auto_tag_fan` is `on`, every
  configured fan target is off (`not fan_currently_on`), and the transition was
  not from `unknown` or `unavailable`.
- When triggered, the `fan_off` branch clears `auto_tag_fan` and cancels
  `fan_runon_timer` if active, so turning a WITB-started fan off manually (while
  occupied or during run-on) and then turning it back on by hand leaves it on
  through vacancy instead of letting run-on shut it off.
- Automations with empty `fan_entity`, `fan_switches`, or `auto_tag_fan`
  continue to validate and keep legacy behaviour unchanged.

---

## [3.7.1] — 2026-12-21 — Apply `fan_claim_if_already_on` to `fan_switches` (#99)

### Fixed
- **`witb_plus_actions_lights_fan.yaml` 3.7.1:** Added
  `{{ fan_claim_if_already_on or (not any_fan_switch_on) }}` to both
  `fan_switches` turn-on branches (`occupied_on` and `fan_on_delay_done`),
  matching the `fan_entity` branch. Previously, `fan_claim_if_already_on: false`
  only gated `fan_entity` and still turned on and tagged `fan_switches` when a
  switch was already `on`, causing vacancy run-off to turn off a manually
  started fan.
- Updated `fan_claim_if_already_on` input description and documentation to note
  that it applies to both `fan_entity` and `fan_switches`. Default remains
  `true` (existing automations that omit it are unchanged).

---

## [3.7.0] — 2026-12-10 — Minimum Home Assistant 2026.12.1 (#56)

- Minimum Home Assistant version raised to 2026.12.1 (`min_version`) in both blueprints.
- `witb_plus_actions_lights_fan.yaml` 3.7.0: the `light_gating_entity` selector now accepts `binary_sensor` and
  `input_boolean`. The gate already evaluated `is_state(<entity>, 'on')`, which works for both, so no
  logic change. `witb_plus_actions_lights.yaml` (deprecated) gets no feature and stays `binary_sensor` only.
- Versions: `witb_plus_actions_lights.yaml` 3.0.4 → 3.0.5; `witb_plus_actions_lights_fan.yaml` 3.6.2 → 3.7.0.

---

## [3.0.6] — 2026-12-29 — Remove no-op `max_exceeded` (#144)

- Remove no-op `max_exceeded: silent` from `witb_plus_actions_lights.yaml` (lights-only variant); it is ignored with `mode: restart`. No behaviour change.

---

## [3.0.4] — 2026-12-09 — Deprecate lights-only variant in favour of Lights + Fan with no fan (#10)

### Deprecated

- **`witb_plus_actions_lights.yaml` (lights-only variant)** is deprecated and
  receives no further fixes. Every fan target and helper in
  `witb_plus_actions_lights_fan.yaml` is optional, so running Lights + Fan with
  fan targets and helpers left empty (`fan_entity`, `fan_switches`,
  `auto_tag_fan`, fan timers, etc.) and both `fan_turn_on_on_occupy` and
  `fan_turn_off_on_vacant` set to `false` (which only prevents fan-related
  startup Config Warnings; other startup validation checks still apply) covers
  lights-only setups while including all fixes from `3.0.8` through `3.6.2`.
- **Metadata & docs only:** renamed to
  `V3 WITB+ Actions - Lights [DEPRECATED] (3.0.4)` with a `DEPRECATED` notice
  in the description, updated the v3 README, docs page, and compatibility
  matrix. The file remains at its existing path so existing imports continue to
  work; automation behaviour does not change.
- **Migration:**
  1. Change `use_blueprint.path` to
     `witb_plus_actions_lights_fan/v3/witb_plus_actions_lights_fan.yaml`
     (`blueprints/automation/witb_plus_actions_lights_fan/v3/witb_plus_actions_lights_fan.yaml`).
  2. Leave fan targets and helpers empty (`fan_entity`, `fan_switches`,
     `auto_tag_fan`, fan timers, etc.) and set both `fan_turn_on_on_occupy` and
     `fan_turn_off_on_vacant` to `false` (both default to `true`; setting them
     to `false` only prevents fan-related startup Config Warnings).
  3. If soft-off (`lights_soft_off_enabled`) or off-verification
     (`lights_off_verify_enabled`) is used, set `cooldown_timer` and set
     `cooldown_duration` to at least 6 seconds (otherwise startup validation
     posts a Config Warning).
  4. Keep every other input as it is (same keys and defaults). New optional
     inputs in Lights + Fan (`manual_off_hold_release` and the
     `lights_on_verification` on-verify group) default to off or the previous
     behaviour.
  5. Review this CHANGELOG from `3.0.8` to `3.6.2` for behaviour changes since
     the lights-only variant branched, especially `3.5.0`, which keeps existing
     brightness on already-on lights.
  6. After migrating, check for a `"WITB+ Actions: Config Warning"` persistent
     notification after the next Home Assistant restart and fix anything it
     lists. The config check runs only when Home Assistant starts and only if
     `startup_cleanup` is on (default); reloading automations does not run it,
     and if `startup_cleanup` is off, the check never runs.

---

## [3.6.2] — 2026-12-08 — Replace missing on-verify icon (`mdi:lightbulb-on-outline`)

### Fixed

- **Icons:** replaced `mdi:lightbulb-check-outline` with `mdi:lightbulb-on-outline`
  on the `lights_on_verification` input section and on the
  `room_slug_actions_lights_on_verify` timer in the v3 package template.
  `mdi:lightbulb-check-outline` is not in the Material Design Icons 7.4.47 set
  that Home Assistant ships, so it renders blank. No behavior change.

---

## [3.6.1] — 2026-12-08 — Warn when cooldown is under 6 s with soft-off or off-verify

### Added

- **Startup config validation (`ha_start`):** warns when the 5 s recently-finished
  auto-off guard can apply (`lights_soft_off_enabled` with `soft_off_timer` set,
  or `lights_off_verify_enabled` with `lights_verify_timer` set) while
  `cooldown_timer` is unconfigured or `cooldown_duration` is under `6 s`.
  Leaving and returning within 5 s of an `occupied_on` timer cancel falls inside
  that guard window and can re-apply the day/night light level; setting
  `cooldown_duration` to at least `6 s` (accounting for whole-second timer
  truncation) mitigates quick re-entry for uninterrupted runs, though an
  interrupted `occupied_on` run before cooldown starts or a Home Assistant
  restart can still hit the 5 s window.
- **Input & docs:** updated `cooldown_duration` description, v3 README, legacy
  doc note, and compatibility matrix for `3.6.1`. No timing or runtime behavior
  changes.

---

## [3.6.0] — 2026-12-08 — Opt-in turn-on verification and retry (on-verify)

### Added

- **Opt-in `lights_on_verification` input section** (default disabled — when
  disabled or missing either helper, every path behaves identically to `3.5.1`):
  - `lights_on_verify_enabled` (boolean, default `false`): enables post-on
    verification when both `lights_on_verify_timer` and
    `lights_on_verify_attempts_helper` are configured.
  - `lights_on_verify_timer` (`timer` entity, `timer.<slug>_actions_lights_on_verify`):
    drives the initial delay and retry intervals without blocking (configured with
    `restore: false` so a post-restart expiry cannot falsely confirm against
    reset `last_changed`).
  - `lights_on_verify_attempts_helper` (`input_number` entity,
    `input_number.<slug>_actions_on_verify_attempts`, min `0`, max `12`, step `1`):
    persists pending check and confirmation state across runs (`0` = no pending
    cycle / confirmed, `1..retries+1` = check `L` pending, `retries+2` = failed).
  - `lights_on_verify_delay` (duration, default `00:00:05`): wait after
    `occupied_on` before the first confirmation check.
  - `lights_on_verify_retries` (slider `0`–`10`, default `2`): maximum retry
    attempts after the initial check.
  - `lights_on_verify_retry_interval` (duration, default `00:00:10`): wait
    between retry turn-on attempts.
  - `lights_on_verify_notify` (boolean, default `true`): posts a persistent
    notification when retries run out.
- **`occupied_on` arming & already-on dismissal:**
  - When on-verify is enabled and configured and `_lights_to_turn_on` is
    non-empty, `occupied_on` starts `lights_on_verify_timer`
    (`lights_on_verify_delay`), sets `lights_on_verify_attempts_helper` to `1`
    (check 1 pending), and turns `auto_tag_lights` `on` (if set) in that order
    **before** calling `light.turn_on` or `lights_on_script` (restart-safe under
    `mode: restart`: keeps pending state durable across interruptions or
    vacancies, and preserves ownership even if a blocking turn-on call outlasts
    the verify delay).
  - When on-verify is enabled and configured and every listed light is already
    `on` at `occupied_on` (including when `lights_claim_if_already_on` is
    `false`), any pending on-verify timer is cancelled, `on_verify_attempts` is
    reset to `0`, and any existing on-verify failure notification is dismissed.
- **`lights_on_verify_done` trigger & branch** (`timer.finished` filtered by
  `lights_on_verify_timer`, gated in top-level `conditions:` by
  `lights_on_verify_configured` and `occupied_effective` being `'on'`, and in
  the branch by `on_verify_attempts` having a valid value in `1..retries + 1`
  so stray timer events at `0`, `retries + 2`, or invalid states do nothing):
  - Uses one cutoff for the whole verify cycle: `occupied_effective`'s
    `last_changed` (occupancy start), falling back to
    `floor(leg_end) - leg_length` (where `leg_end` is
    `trigger.event.data.finished_at`, then `trigger.event.time_fired`, then
    `now()`, and `leg_length` is `lights_on_verify_delay` when
    `on_verify_attempts <= 1`, else `lights_on_verify_retry_interval`) only if
    `occupied_effective`'s `last_changed` is missing.
  - Evaluates each entity in `lights_list`: confirmed if `'on'`, or `'off'`
    with `last_changed >= cutoff` (so a light a person turned off after an
    initial turn-on stays confirmed and excluded on every later check of the
    cycle); `'unavailable'` and `'unknown'` count as unconfirmed.
  - **All confirmed:** resets `on_verify_attempts` to `0` and dismisses the
    persistent notification.
  - **Automatic control no longer allowed** (`override_ok` false,
    `lights_control_enabled` false, `lights_ok_to_turn_on` false, or in-bed
    suppression applies): stops without retrying or notifying, leaving
    `on_verify_attempts` as is (`>= 1`).
  - **Unconfirmed remain with retries left (`attempts <= retries`):**
    sets `on_verify_attempts` to `attempts + 1`, restarts
    `lights_on_verify_timer` (`lights_on_verify_retry_interval`), ensures
    `auto_tag_lights` is `on` (if set and currently `off`) before the service
    call, and re-sends `light.turn_on` or `lights_on_script`
    (`reason: on_verify_retry`) to only the unconfirmed lights.
  - **Retries exhausted (`attempts >= retries + 1`):** sets
    `on_verify_attempts` to `retries + 2` (`"failed"`) and, when
    `lights_on_verify_notify` is `true`, creates/replaces a persistent
    notification (`witb_actions_lights_on_verify_<id>`) naming the automation
    and each unconfirmed light.
- **Stalled check re-arm:**
  - When on-verify is enabled and configured, `occupied_effective` is `'on'`,
    `lights_on_verify_timer` is not active, and `on_verify_attempts` is in
    `1..retries + 1`, a single re-arm step as the **last** top-level action
    (after the main `choose`, including fan-on and cooldown steps, reading live
    timer and attempts state) starts `lights_on_verify_timer` for `1 s` for
    every trigger except `lights_on_verify_done`, vacancy triggers
    (`vacancy_began`, `lights_off`, `manual_hold_release`), and `ha_start`,
    preventing the `1 s` handler restart from interrupting fan or cooldown
    steps. `occupied_on` is eligible for this final re-arm when it did not
    start a new cycle. `ha_start`
    is excluded because startup resets `last_changed` across entities and could
    falsely confirm a still-off light; the pending value stays (suppressing
    `manual_off_hold`) until the next non-excluded trigger re-arms or the cycle
    ends.
- **`manual_off_hold` & lifecycle reset rules:**
  - When on-verify is enabled and configured, `manual_off_hold` also requires
    valid helper states (`has_value`), `lights_on_verify_timer` not active, and
    `on_verify_attempts == 0`, so a pending or failed turn-on never blocks quick
    re-entry.
  - Both vacancy guards (`vacancy_began` and the `lights_off_delay` 0 immediate
    path) and the timer cancel at the top of `occupied_on` cancel
    `lights_on_verify_timer` while leaving `on_verify_attempts` as is.
  - `on_verify_attempts` resets to `0` only in `lights_off`, the
    `manual_hold_release` clear, `occupied_on` (when all listed lights are
    already `on`), confirmed `lights_on_verify_done`, and startup cleanup
    (`ha_start`).
- **Startup config validation:** warns when `lights_on_verify_enabled` is
  `true` and either `lights_on_verify_timer` or `lights_on_verify_attempts_helper`
  is unset.
- **Package template, v3 README, hook docs, and compatibility matrix** updated for
  `3.6.0`.

### Known limits

- A check stopped because automatic control is no longer allowed
  (`override_ok`, `lights_control_enabled`, `lights_ok_to_turn_on`, or in-bed
  suppression) leaves `on_verify_attempts` pending (`1..retries + 1`), so a
  later non-excluded trigger while still occupied can re-arm and retry the
  lights if automatic control is allowed again.
- With on-verify on, `auto_tag_lights` is set before the turn-on call, while
  fan-on and cooldown steps still run after the call; if a turn-on call blocks
  past `lights_on_verify_delay` and `lights_on_verify_done` restarts the run,
  those post-call fan and cooldown steps can be skipped for that entry.
- An occupancy recovery (`unavailable` → `on`) re-runs `occupied_on` and moves
  `occupied_effective`'s `last_changed` cutoff forward, so a light a person
  turned off earlier in the cycle can be retried (consistent with `3.5.1`).
- A light that comes on late after a failed on-verify leaves
  `on_verify_attempts > 0`, so a person turning it off during that occupancy
  cycle does not create a manual-off hold until the next cycle (the late light is
  still turned off at `lights_off`).
- `unavailable` and `unknown` lights at the on-verify check count as
  unconfirmed and are retried/notified.
- An `unavailable` → `off` transition inside the on-verify window produces
  `last_changed >= cutoff` and counts as confirmed.
- Because the cycle cutoff is anchored to `occupied_effective`'s
  `last_changed` (occupancy start), a light changed during the `on_debounce`
  window before `occupied_on` runs has `last_changed >= cutoff` and counts as
  person-owned (confirmed).

---

## [3.5.1] — 2026-12-08 — Preserve person re-ons during off-verification on occupancy return

### Fixed

- **Keep person re-ons made during off-verification when occupancy returns (`occupied_on`).**
  Previously, whenever `auto_off_in_flight` was `true` at run start, `occupied_on`
  restored every listed light at the day/night level regardless of
  `lights_claim_if_already_on`. When a person turned a light back on at a chosen
  brightness while vacant during the off-verification window (for example, when
  a wall-on light also asserts occupancy), `occupied_on` cancelled
  `lights_verify_timer` and overwrote the chosen brightness before
  `lights_verify_done` could run. Now, at run start (before `occupied_on` cancels
  `lights_verify_timer` and resets `lights_verify_attempts_helper`):
  - When `lights_verify_timer` is `active` (and `soft_off_in_flight` is
    `false`), `occupied_on` derives the latest automatic off-command timestamp
    from the verify timer entity's own attributes
    (`floor(as_timestamp(finishes_at))` minus its running `duration` attribute,
    because Home Assistant publishes active timer `duration` as whole seconds
    while `finishes_at` can carry sub-second fractions and timer start is
    whole-second) and sets the person-on cutoff to `latest_off + 2 s`. Neither
    `lights_verify_attempts_helper` nor the
    delay/retry inputs are used for this cutoff, so helper defaults and input
    format differences cannot skew it. Note that `occupied_on` uses the latest
    off attempt + 2 s, whereas `lights_verify_done` estimates its cutoff from
    the first off time + 2 s (both use a 2 s margin).
  - Each configured light entity whose own state is `'on'` with `last_changed >=
    cutoff` is treated as a person's re-on and kept (excluded from
    `_lights_to_turn_on`, not passed to `light.turn_on` or `lights_on_script`).
    Because the configured light entity's `last_changed` is checked directly, an
    `unavailable` → `on` recovery or a light group switching `on` after the
    cutoff is kept, whereas a light group that was already `on` is restored.
    Every other light (`'off'`, `'unavailable'`, `'unknown'`, or `'on'` since
    before the cutoff — e.g. still fading or a missed off) is restored at the
    day/night level. If `finishes_at` or `duration` is missing or unparseable,
    `occupied_on` falls back to restoring all listed lights.
  - During the verify recently-finished `idle` window (`idle` under 5 s ago with
    `auto_tag_lights` still `on`, or time-only if unset), `occupied_on` performs
    no per-light keep and restores all listed lights. When `auto_tag_lights` is
    configured, this window covers only the milliseconds between timer expiry
    and the finish handler, or a failed verify with
    `lights_off_keep_tag_on_failure`; with no `auto_tag_lights` helper
    configured, the fallback window is time-only and covers the full 5 s after
    any verify finish, so a re-on handed back by a successful verify is still
    restored if occupancy returns within 5 s.
  - When `soft_off_timer` is in flight (`soft_off_active` or
    `soft_off_recently_finished`), behavior is unchanged: all listed lights are
    restored at the day/night level.
  - **Tag handling (`auto_tag_lights`):** if `lights_claim_if_already_on` is
    `true` (or any light is turned on by the run), `auto_tag_lights` is turned
    `on` when at least one light is kept or turned on; if
    `lights_claim_if_already_on` is `false` and every listed light was kept
    (nothing turned on by the run), `auto_tag_lights` is cleared (`turn_off`) so
    the person retains ownership, matching no-auto-off-in-flight behavior.
  - `lights_verify_timer` cancellation and `lights_verify_attempts_helper` reset
    in `occupied_on` are unchanged.
- Updated blueprint `description`, input descriptions (`lights_on_script`,
  `lights_claim_if_already_on`), v3 README, and compatibility docs for `3.5.1`.

---

## [3.0.3] — 2026-12-08 — Render native boolean false in optional-input variables (lights-only variant) (#2)

### Fixed

- **Optional-input variable fallback branches** (`manual_off_hold`, `_lights_still_on`):
  replace bare `false` with `{{ false }}` so Home Assistant's variable parser evaluates
  omitted optional inputs to native boolean `False` instead of the truthy string
  `'false'` (which caused `{{ not manual_off_hold }}` and `{{ not _lights_still_on }}`
  guards to evaluate `False` when `auto_tag_lights` or `lights` were left empty).
- When `lights` is empty (script-only setup), the off-verify step now passes on the
  first check instead of re-calling `lights_off_script` until retries run out.
- With no auto-tag helper configured, the manual-off hold no longer blocks lights-on.

---

## [3.5.0] — 2026-12-07 — Preserve existing brightness, auto-off hold isolation, and re-on verify stop

### Fixed

- **Automatic offs no longer trigger `manual_off_hold` and re-entry restores in-flight offs (including the verify-expiry window).**
  Previously, `manual_off_hold` checked only `auto_tag_lights` on and no light on,
  while `lights_verify_timer` was left running after `lights_off` / `soft_off_done`
  and cleared only when `lights_verify_done` finished. When occupancy returned
  while `lights_verify_timer` or `soft_off_timer` was active — or during the brief
  window where Home Assistant sets `lights_verify_timer` to `idle` before
  dispatching `timer.finished` — `occupied_on` cancelled the timer and saw
  `manual_off_hold` = `true`, leaving lights off; and the subsequent
  `lights_verify_done` could also cancel `occupied_on` under `mode: restart`
  before its in-branch vacancy check ran. Now:
  - Run-start variables normalize `lights` (`lights_list`) and compute
    `soft_off_recently_finished` and `lights_verify_recently_finished` (the
    respective timer just finished and its finish step hasn't run yet: `idle`
    with `last_changed` under 5 s ago and `auto_tag_lights` still `on`, or
    time-only if `auto_tag_lights` is unset) and `auto_off_in_flight`
    (`soft_off_active or soft_off_recently_finished or lights_verify_active or
    lights_verify_recently_finished`), closing both the soft-off-to-verify
    handoff race and the verify timer-idle-before-event race via timer + tag
    state rather than `context.parent_id` (which would misclassify wall dimmers
    routed through an HA automation). Requiring `auto_tag_lights` still `on`
    ends the window as soon as the finish handler releases ownership (verified
    off, person re-on, or verify-disabled `soft_off_done`), so a handed-back
    light is kept rather than overridden.
  - `manual_off_hold` requires `auto_tag_lights` on, `not any_light_on`, and
    `not auto_off_in_flight`. A person turning lights off while occupied (when
    no automatic off is in flight) still holds as before.
  - When `auto_off_in_flight` is `true` at run start, `occupied_on` passes the
    outer lights-on gate regardless of `lights_claim_if_already_on` and restores
    all listed lights (or passes all listed lights to `lights_on_script`) at the
    day/night level.
  - Direct-off (`lights_off`), `soft_off_done`, and `lights_verify_done` retries arm or
    restart `lights_verify_timer` (or clear `auto_tag_lights` when verify is disabled on
    initial off) before calling `light.turn_off` / `lights_off_script`, so a `mode: restart`
    cancellation from `occupied_on` mid-turn-off never leaves `auto_tag_lights` on with
    verify idle.
  - Top-level `conditions:` gate `lights_verify_done`, `soft_off_done`, and
    `fan_runon_done` on `occupied_effective` being `'off'`, and `fan_on_delay_done` on
    `occupied_effective` being `'on'`, so no-op `timer.finished` events cannot restart
    and cancel an active occupancy-change run.
  - **Known limits:**
    - *Verify disabled:* with `lights_off_verify_enabled` disabled (or
      `lights_verify_timer` unset), with or without soft-off, `lights_off` and
      `soft_off_done` clear `auto_tag_lights` before sending the final off
      command, so there is no in-flight signal during the fade; re-entry while
      a fading light still reports `on` can skip relighting and leave the room
      dark. Enable off-verification with `lights_verify_timer` for guaranteed
      re-entry recovery.
    - *HA restart mid-off:* after a Home Assistant restart mid-off, timers are reset
      to `idle` (not restored) while `auto_tag_lights` is restored; a light that
      then reads `off` holds like a person's off until the next vacant cycle (or
      startup cleanup) clears `auto_tag_lights`.
- Blueprint `description` updated to reference `CHANGELOG_witb_plus_actions_lights_fan.md`
  and document the timer-before-off ordering, `auto_off_in_flight` recently-finished
  (timer idle < 5 s with tag still on, plus soft-off handoff) window,
  cutoff-based re-on stop, and verify-disabled / HA-restart limits.
- `source_url` fixed (carried from unreleased metadata fix).

### Changed

- **Claim already-on lights without re-sending `light.turn_on` / `lights_on_script`.**
  When no automatic off is in flight at run start (`not auto_off_in_flight`) and
  `lights_claim_if_already_on` is `true` in `occupied_on`, lights that are already
  `on` are claimed by turning `auto_tag_lights` on without calling `light.turn_on`
  or `lights_on_script`, preserving existing brightness. Only lights not currently
  `on` are turned on (or passed in the `lights` payload to `lights_on_script`; when
  `lights` is empty, `lights_on_script` is still called as before). When
  `lights_claim_if_already_on` is `false`, `not auto_off_in_flight`, and any light
  is already `on`, the ON branch does not run (3.4.0 parity). When
  `auto_off_in_flight` is `true`, all listed lights are restored at the day/night
  level regardless of `lights_claim_if_already_on`.
- **`lights_verify_done` stops when a light is turned back on.** While
  `occupied_effective` is `off`, if any light in `lights` is `on` with
  `last_changed` at or after the automatic off cutoff
  (`now() - (verify_delay + attempts * retry_interval) + 2 s`), `lights_verify_done`
  treats it as a re-on (whether from a wall switch, dashboard, or dimmer
  automation): it does not retry, clears `auto_tag_lights`, resets
  `lights_verify_attempts` to `0`, and leaves the light on. The `+ 2 s` margin
  prevents Home Assistant's whole-second timer rounding from treating a pre-existing
  `on` light after a missed off as a re-on (known limit: turning a light back on
  within ~2 s of the automatic off gets one retry off). Lights that never went off
  or are `unavailable`/`unknown` are still retried as before.

## [3.4.0] — 2026-12-03 — Early manual-off hold release and blocker release evaluation

### Added

- **Optional `manual_off_hold_release` input** (duration selector in Lights,
  default `00:00:00` = disabled = 3.3.0 behavior). Parsed to float seconds in
  `trigger_variables` (`manual_off_hold_release_s`). When `> 0`, enables a
  `manual_hold_release` state trigger on `occupied_effective` (`to: "off"`,
  `for: !input manual_off_hold_release`) that clears `auto_tag_lights` only when
  no blocking entity is on, all lights in `lights` are off, and none are
  `unavailable`/`unknown` (`override_ok`, `force_ok`, `auto_tag_lights` set and
  `'on'`, `not any_light_on and not any_light_unavailable`), then mirrors the
  vacancy lights-already-off cleanup
  (cancels `soft_off_timer` and `lights_verify_timer` if configured, and starts
  `fan_runon_timer` when `fan_runon_starts_after_lights_off` and the fan-off
  conditions hold) so fan run-on is not skipped when `lights_off` later sees
  `auto_tag_lights` off. Allows re-entry after a manual off to re-enable
  automatic lighting sooner than `lights_off_delay`.
- **`blocker_released` trigger** watching `blocking_entities` (`to: "off"`,
  gated with `enabled:` when `blocking_entities` is non-empty). Evaluates
  vacancy duration `vacant_for_s` (`now() - last_changed` of
  `occupied_effective`, `0` when not `'off'`):
  - When `vacant_for_s >= lights_off_delay_s`, runs the existing `VACANT -> LIGHTS
    OFF` branch (`override_ok`, `force_ok`, and tag checks; if multiple blockers
    are configured, `force_ok` waits until all are off), so releasing a blocking
    entity while already vacant past `lights_off_delay` turns lights off
    immediately via the configured path (soft-off / OFF hook / verify / fan
    run-on).
  - When `manual_off_hold_release` is enabled (`manual_off_hold_release_s > 0`)
    and `manual_off_hold_release_s <= vacant_for_s < lights_off_delay_s`, runs
    the `manual_hold_release` branch instead (all its guards apply; if lights
    are still on, the release branch does nothing and the pending `lights_off`
    trigger handles turn-off at `lights_off_delay`). The two branches are
    mutually exclusive.
- **Top-level `conditions:` guard** so `mode: restart` cannot cancel in-flight
  runs on early blocker releases or boundary races: passes all other triggers
  unchanged, passes `blocker_released` only when `occupied_effective` is `'off'`
  and `vacant_for_s >= min(manual_off_hold_release_s, lights_off_delay_s)` when
  `manual_off_hold_release` is enabled (otherwise `>= lights_off_delay_s`), and
  passes `manual_hold_release` only when `occupied_effective` is `'off'`.

## [3.3.0] — 2026-12-01 — Pass occupancy_entity to the OFF hook

### Added

- All four `script.turn_on` calls for `lights_off_script` (`vacancy_off`,
  `soft_off`, `verify_retry`, `startup_cleanup`) now also pass
  `occupancy_entity` set to `!input occupied_effective`, allowing OFF hooks
  (such as `witb_lights_off_hook_vzw31sn` v2.3.0+) to yield delayed/retried
  OFF commands if the room becomes occupied again.
- Updated `lights_off_script` input description, v3 README, docs page, and
  compatibility matrix with the updated OFF hook payload contract.
- No other logic changes; backward compatible with scripts that ignore the new
  variable.

## [3.2.0] — 2026-12-01 — Pass occupancy_entity to the ON hook

### Added

- `script.turn_on` for `lights_on_script` (`reason: occupied_on`) now also
  passes `occupancy_entity` set to `!input occupied_effective`, allowing ON
  hooks (such as `witb_lights_on_hook_vzw31sn` v2.3.0+) to recheck occupancy
  before executing delayed light commands after a wait or recovery loop.
- Updated `lights_on_script` input description, v3 README, and docs page with
  the updated ON hook payload contract.
- No other logic changes; backward compatible with scripts that ignore the new
  variable.

## [3.1.0] — 2026-12-01 — Pass lighting payload variables to hook scripts

### Added

- All `script.turn_on` calls to `lights_on_script` and `lights_off_script` now
  pass `data.variables` so hook scripts receive WITB's resolved lighting payload:
  - **`lights_on_script`** (`reason: occupied_on`): `lights` (`!input lights`),
    `brightness_pct` (`light_brightness_pct`), `transition` (`transition_on_actual`),
    `is_night` (`is_night`), and `reason`.
  - **`lights_off_script`**: `lights` (`!input lights`), `transition`
    (`!input transition_off`), and `reason` across all four off paths:
    `vacancy_off`, `soft_off`, `verify_retry`, and `startup_cleanup`.
- Updated `lights_on_script` and `lights_off_script` input descriptions, v3 README,
  and docs page with the hook payload contract.
- No changes to tag handling, conditions, timers, or direct `light.turn_on`/
  `light.turn_off` paths; backward compatible with scripts that ignore variables.

## [3.0.8] — 2026-11-28 — Fix lights-off run cancelled when lights_off_delay is 0

### Fixed

- **FIX — lights-off run cancelled when `lights_off_delay` is 0.** When
  `lights_off_delay` is 0, both the `lights_off` trigger and the `vacancy_began`
  trigger fire on the same occupancy transition to `off`. Under `mode: restart`,
  the second trigger can cancel the `lights_off` run at a service-call step after
  turning lights off but before clearing `auto_tag_lights` (or starting
  `lights_verify_timer`), leaving the light off with the auto-tag still `on` so
  subsequent `occupied_on` runs are blocked by `manual_off_hold`.
  *(Workaround on 3.0.7: set `lights_off_delay` to 1 second or more so the two
  triggers do not fire together.)*

### Changed

- Added top-level `trigger_variables` (`lights_off_delay_raw` and
  `lights_off_delay_s`) converting `lights_off_delay` to float seconds
  (including fractional values and milliseconds) across duration mappings,
  `HH:MM:SS(.f)` / `HH:MM` / seconds strings, and plain numeric values.
- Added `enabled: "{{ lights_off_delay_s | float(0) > 0 }}"` to the
  `vacancy_began` trigger so it is not attached when `lights_off_delay` is 0.
- Added an initial `if` step at the top of `actions:` (when
  `trigger.id == 'lights_off'` and `lights_off_delay_s | float(0) <= 0`) that
  runs the `vacancy_began` fan on-delay cancellation and fan run-on timer start
  before the main `choose` executes `lights_off`.
- Computed `lights_off_delay_raw` and `lights_off_delay_s` in
  `trigger_variables` (for `enabled:`) and again in `variables` so the action
  guard doesn't depend on trigger variables being merged into run variables.
- Rooms with `lights_off_delay` above 0 behave identically to 3.0.7.
- Updated the blueprint description and v3 README to clarify that under
  `mode: restart` any service call is a potential cancellation point (and that
  3.0.8 prevents the zero-delay vacancy trigger collision).

## [3.0.7] — 2026-10-22 — Restore fan on-delay branch

### Fixed

- **FIX — fan on-delay never turned the fan on.** The `fan_on_delay_done` action branch
  ("FAN ON DELAY DONE -> FAN ON") was dropped in 3.0.6, while its trigger remained: a room
  with `fan_on_delay_timer` started the timer, it finished, and nothing turned the fan on.
  The branch is restored unchanged from 3.0.5, in the same place (after the occupied
  branch, before VACANT).
- **FIX — startup validation and cleanup restored.** 3.0.6 cut the STARTUP section off partway
  through the `_issues` template. Restored from 3.0.5: the four missing config checks
  (`lights_off_verify_enabled` without `lights_verify_timer`, retries without
  `lights_verify_attempts_helper`, fan on-delay without `fan_on_delay_timer`, fan actions with
  no fan configured), the `persistent_notification.create` config warning, and the restart
  cleanup sequence (`startup_cleanup_delay`, override/blocking/vacancy gates, 15 s double-check,
  auto-tagged lights off, auto-tagged fan off), plus the three STARTUP header comment lines.
  The startup branch is identical to 3.0.5's.

## [3.0.5] — 2026-03-22 — Universal fan switch actions

### Fixed

- **FIX — `fan_switches` actions now use `homeassistant.turn_on/off` instead of
  `switch.turn_on/off`.** Some manufacturers wire fan speed controls as `light`
  domain entities rather than `switch`. The previous `switch.*` service calls were
  no-ops for those entities, leaving the fan uncontrolled. All 6 fan_switches action
  sites (occupied_on immediate path, fan_on_delay_done, fan_runon_done, vacancy fan-off,
  fan_gate_cleared, startup cleanup) now use the universal `homeassistant` domain
  services which work on any entity domain. The selector already allowed both `switch`
  and `light` entities — the action calls now match.

---

## [3.0.4] — 2026-03-22 — Rename claim inputs, flip logic

### Changed

- **RENAME — `skip_on_if_any_light_on` → `lights_claim_if_already_on`.**
  The old name described a side effect (skipping the ON action); the new name
  describes the intent (claiming ownership of pre-existing light state). Default
  changed from `true` (skip by default) to `true` (claim by default) — the
  polarity of the input has flipped so `true` now means the opposite of what
  `skip=true` meant. The automation now claims ownership by default, which is
  the correct posture: if a blueprint is deployed for a room, it should control
  that room unless explicitly told not to.

  Logic in `occupied_on` updated accordingly:
  `(not skip_on_if_any_light_on) or (not any_light_on)`
  → `lights_claim_if_already_on or (not any_light_on)`

  **Migration:** Any room that previously relied on the default (`skip_on_if_any_light_on`
  not set, defaulting to `true` = skip) will now claim by default. If you have a room
  where you intentionally did not want the automation to claim pre-existing light state,
  explicitly set `lights_claim_if_already_on: false`.

- **RENAME — `fan_skip_on_if_already_on` → `fan_claim_if_already_on`.**
  Same rationale as above. Default is `true` (claim). Both the immediate-on path
  and the `fan_on_delay_done` path updated.

  Logic updated in both fan-on conditions:
  `(not fan_skip_on_if_already_on) or (not fan_is_on)`
  → `fan_claim_if_already_on or (not fan_is_on)`

  **Migration:** Same as lights — if you had a room where you intentionally set
  `fan_skip_on_if_already_on: false`, set `fan_claim_if_already_on: false` instead.
  All other rooms get claim-by-default automatically.

---

## [3.0.1] — 2026-03-22 — Rename claim input, flip logic (lights-only variant)

### Changed

- **RENAME — `skip_on_if_any_light_on` → `lights_claim_if_already_on`.**
  Same change as `lights_fan` v3.0.4 above. Applies to the lights-only blueprint.
  Default is `true` (claim by default). Logic condition flipped identically.

  **Migration:** Same as above — if you intentionally had a room not claiming
  pre-existing state, set `lights_claim_if_already_on: false` explicitly.

---

## [3.0.3] — 2026-03-09 — Post-Delay Vacancy Guard Fix

### Fixed

- **FIX — Post-delay occupancy check moved to outer sequence level.** The occupancy
  re-check after `fan_on_delay_done` must live at the outer `choose` condition level,
  not inside a nested sequence. Previously, a room going vacant during the fan on-delay
  could still trigger fan turn-on because the inner guard was not evaluated at the
  correct nesting depth. The check `is_state(occ, 'on')` is now a top-level condition
  on the `fan_on_delay_done` branch, ensuring vacancy mid-delay correctly aborts the
  fan turn-on.

---

## [3.0.2] — 2026-03-09 — min_version bump

### Changed

- **`min_version` bumped to `2026.3.0`** to reflect selector and trigger features used.

---

## [3.0.1] — 2026-03-03 — Fix fan_gate_cleared trigger crash

### Fixed
- **FIX — CRITICAL: Blueprint generates invalid automation for any room that does
  not configure `fan_vacancy_gate_entity`.** The `fan_gate_cleared` trigger uses
  `entity_id: !input fan_vacancy_gate_entity`. When the input is not provided, HA
  resolves the default `''` to `None` for the trigger's `entity_id` field and rejects
  the entire automation with "Entity is neither a valid entity ID nor a valid UUID".
  Every room without a vacancy gate — i.e. most rooms — was affected.

  Fix: changed `fan_vacancy_gate_entity` input `default` from `''` to `[]`. HA
  2024.4+ silently skips state triggers whose `entity_id` is an empty list, so the
  trigger is omitted entirely for unconfigured rooms. Added `fan_gate_enabled`
  variable (`fan_vacancy_gate_entity is string and fan_vacancy_gate_entity | length > 0`)
  and updated `fan_ok_to_turn_off` and the `fan_gate_cleared` condition guard to use
  it instead of `== ''` comparisons.

  This is the same pattern used in WITB+ v4.2 for all optional trigger entities
  (FIX #7 in that CHANGELOG).

---

## [2.3.3] — 2026-03-09 — Post-Delay Vacancy Guard Fix

### Fixed

- **FIX — Post-delay occupancy check moved to outer sequence level.** The occupancy
  re-check after the lights-off delay must live at the outer `choose` condition level.
  Previously, a room going vacant during the delay could still proceed through nested
  sequences because the guard was evaluated at the wrong nesting depth. The check is
  now a top-level condition on the `lights_off` branch, ensuring vacancy mid-delay
  correctly aborts the sequence.

---

## [2.3.2] — 2026-03-03 — Fix fan_gate_cleared trigger crash

### Fixed
- **FIX — CRITICAL: Same as v3.0.1 above.** `fan_vacancy_gate_entity` default
  changed from `''` to `[]`. Added `fan_gate_enabled` variable. Updated
  `fan_ok_to_turn_off` and condition guard. See v3.0.1 entry for full rationale.

---

## [3.0.0] — 2026-03-03 — Fully Event-Driven

### Summary
All blocking `delay:` steps in action sequences have been replaced with dedicated
timers. Every automation run now completes in milliseconds across all paths.
`mode:restart` is fully safe — no run can be killed mid-sequence while waiting.

### Added
- **`fan_on_delay_timer`** input (`timer.<slug>_actions_fan_on_delay`): replaces the
  blocking `delay:` in the `occupied_on` fan-on sequence. When delay > 0 and this
  timer is configured, `occupied_on` starts the timer and returns immediately. The new
  `fan_on_delay_done` trigger fires when the timer expires and performs the actual
  fan turn-on, guarded by `is_state(occ, 'on')` so a mid-delay vacancy cancels it.

- **`soft_off_timer`** input (`timer.<slug>_actions_soft_off`): replaces the `delay:
  00:00:15` in the soft-off dim warning sequence. `lights_off` dims to 10% and starts
  this 15 s timer, then returns immediately. The new `soft_off_done` trigger fires when
  the timer expires and sends the full `light.turn_off`, then chains into verify.

- **`lights_verify_timer`** input (`timer.<slug>_actions_lights_verify`): replaces the
  verify delay and the entire `repeat:` retry loop. After lights-off, the timer is
  started with `lights_off_verify_delay` as duration. When `lights_verify_done` fires:
  - Lights confirmed off → clear tag, reset counter.
  - Still on, retries remaining → increment counter, retry turn-off, restart timer
    with `lights_off_verify_retry_interval`.
  - Retries exhausted → handle tag per `lights_off_keep_tag_on_failure`, reset counter.

- **`lights_verify_attempts_helper`** input (`input_number.<slug>_actions_verify_attempts`):
  persists the retry count across independent timer-fired runs. Reset to 0 on
  `occupied_on` and after each verify cycle (pass or exhausted). If not configured,
  only a single verify check is performed (no retries).

- **Three new trigger IDs**: `fan_on_delay_done`, `soft_off_done`, `lights_verify_done`.
  All use `event_data` scoping so they only fire for this room's specific timer.

- **Package template v3**: adds `soft_off`, `lights_verify`, `fan_on_delay` timers
  and `verify_attempts` input_number. Adds five new binary_sensor indicators:
  `soft_off_active`, `lights_verify_active`, `fan_on_delay_active` (plus existing
  `cooldown_active`, `fan_runon_active`). All useful for dashboard diagnostics.

### Changed
- `occupied_on` now cancels all four vacancy-side timers (`fan_runon`, `fan_on_delay`,
  `soft_off`, `lights_verify`) and resets `verify_attempts` to 0 when room re-occupies.
  This ensures no stale timers fire after a re-occupy.
- `vacancy_began` now cancels `fan_on_delay_timer` as its first action, ensuring the
  fan never turns on after the room goes vacant mid-delay.
- Fan run-on timer is still started before the verify block per the v2.3.1 fix,
  preserving immunity to restart at that point.
- `timer_finished` trigger ID renamed to `fan_runon_done` for clarity (breaking
  change from v2 instances — update any custom YAML referencing this ID).
- Startup cleanup retains two blocking `delay:` steps (`startup_cleanup_delay` +
  `00:00:15` double-tap). These are intentional — `ha_start` fires once per restart
  and the stuck-state risk is negligible compared to the complexity of making them
  event-driven.

### Migration from v2
This is a **new blueprint in a new folder** (`v3/`). v2 instances continue working
unchanged. To migrate a room:
1. Generate a new v3 package from `witb_plus_actions_lights_fan_package_template.yaml`
   (v3 version) and load it — this creates the four new helpers.
2. Restart HA so helpers exist.
3. Create a new automation from the v3 blueprint for the room.
4. Wire all existing inputs plus the four new timer/number inputs.
5. Disable the v2 automation for that room.
6. The companion `witb_plus_actions_cleanup` blueprint is still recommended
   but is no longer the primary safety net.

### Removed
- Blocking `delay:` steps from all non-startup action sequences.
- Inline `repeat:` retry loop (replaced by event-driven verify cycle).

---

## [2.3.1] — 2026-03-03 — Fan Run-On Orphan Fix + Tag Cleanup Blueprint

### Fixed
- **FIX — CRITICAL: Fan run-on timer orphaned by mode:restart mid-sequence.**
  The `timer.start` for the fan run-on was previously located after the lights
  verify/retry block in the `lights_off` sequence. Any `mode:restart` kill during
  verify/retry delays would prevent the timer from starting. The fan would stay ON
  permanently with no timer ever firing to turn it off.

  Fix: `timer.start` is now called before the verify block, immediately after the
  first `light.turn_off` command. `timer.start` on an already-running timer is
  idempotent, so early invocation is safe in all paths. `timer_finished` still
  owns the actual fan-off.

- **FIX: `auto_tag_lights` stuck ON after mode:restart kill during verify loop.**
  Addressed by the new companion cleanup blueprint (see Added below).

### Added
- **Companion blueprint: `witb_plus_actions_cleanup.yaml` v1.0.0.**
  Belt-and-suspenders automation that catches `auto_tag_lights` or `auto_tag_fan`
  stuck-ON states. Inputs mirror the Actions instance for the same room.
  Deploy one instance per room alongside the Actions automation.

### Changed
- Verbose inline `# FIX v2.3.x` comment blocks removed from blueprint YAML.
  Replaced with brief `# See CHANGELOG vX.Y.Z` pointers.

---

## [2.3.0] — 2026-03-xx — External Gating (Lights + Fan)

### Added
- **`light_gating_entity`** (optional `binary_sensor`): replaces inline lux/sun
  evaluation. Must be ON for lights to assert. Leave empty for no gating.
- **`fan_vacancy_gate_entity`** (optional `binary_sensor`): replaces inline humidity
  polling loop. OFF = hold fan on; ON = ok to turn fan off. New `fan_gate_cleared`
  trigger fires when this transitions ON while room is vacant and fan is running.
- **`lights_ok_to_turn_on`** and **`fan_ok_to_turn_off`** variables.

### Removed
- Inline lux threshold inputs and evaluation logic.
- Inline humidity hold inputs and polling `while` loop.

### Migration
Create external automations for lux/humidity that write to a `binary_sensor`, then
wire into `light_gating_entity` / `fan_vacancy_gate_entity`.

---

## [2.2.1] — 2026-02-26 — Bed Sensor Integration

### Added
- **`bed_occupied`** (optional `binary_sensor`): bed presence sensor.
- **`suppress_lights_on_when_in_bed`** (boolean, default `true`): prevents
  `occupied_on` from turning lights ON when bed sensor is ON and lights are OFF.
  Solves midnight bathroom return and in-bed motion event false assertions.
- **`in_bed`** variable with safe `none`/`''` guard.
- **`manual_off_hold`** variable: detects user-manually-off state and prevents
  re-assertion until next vacancy cycle.

---

## [2.2.0] — 2026-02-xx — Reliability Fixes

### Fixed
- **FIX #1 — CRITICAL:** `timer_finished` scoped to `fan_runon_timer` via
  `event_data` filter — previously fired on every `timer.finished` in the instance.
- **FIX #2 — CRITICAL:** `override_ok` and `force_ok` inlined in all blocking
  loops — previously frozen at trigger time.
- **FIX #3:** Lux hysteresis actually implemented (`lux_value < lux_threshold * 1.1`).
- **FIX #4:** `fan_runon_active` and `any_light_on` re-evaluated inline in startup
  cleanup instead of using stale top-level variables.
- **FIX #5:** `fan_switches` domain selector indentation corrected.
- **FIX #6:** Optional entity defaults standardized (`''` / `[]`).
- **FIX #7:** Removed stale comment contradicting hysteresis fix.
- **FIX #8:** Startup cleanup checks use inline live evaluation.

---

## [2.1.1] — Initial tracked release — Feature baseline

### Features
- Soft-Off Warning, Dynamic Fan Run-On, Lux Hysteresis (advertised; applied in FIX #3),
  Hardened Startup Cleanup, availability checks in verification loops.

---

## Roadmap / known considerations
- `manual_off_hold` resets only on vacancy. To re-arm while still occupied, toggle
  `auto_tag_lights` off or use `automation_override` then re-enter.
- Per-side bed suppression (Left/Right) not yet a blueprint input.
- Startup cleanup `delay:` steps are intentionally left blocking in v3 — low risk.
- A `sleep_mode` input_boolean is planned to allow "in bed but allow auto-ON"
  as a distinct state from in-bed + suppress.
