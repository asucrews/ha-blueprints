# WITB+ Actions (Lights + Fan) — v3

This folder contains the **actions blueprints** that pair with WITB+ occupancy.

Use this when you already have room occupancy sensors from `witb_plus/v4` (for example
`binary_sensor.<slug>_occupied_effective`) and want reliable light/fan actions with
safety tags, external gating, and fully event-driven execution.

---

## 1. Blueprints

### `witb_plus_actions_lights_fan.yaml` — main actions blueprint (v3.8.0)

Controls lights and fan for a single room based on occupancy state changes from
`binary_sensor.<slug>_occupied_effective`. Key behaviors:

- **Fully event-driven (v3.0.0)** — all blocking `delay:` steps replaced with
  dedicated timers. Runs complete in milliseconds, though under `mode: restart`
  any service call is a point where a run can be cancelled. Since v3.0.8, when
  `lights_off_delay` is 0 the `vacancy_began` trigger is disabled and `lights_off`
  runs the vacancy fan steps itself so the lights-off run cannot be cancelled by
  its twin trigger.
- **Lights ON/OFF** with day/night brightness profiles and configurable transition speeds.
- **Soft-off warning** — dims to 10% and starts `soft_off_timer` before full lights-off.
- **Lights verify (off)** — arms `lights_verify_timer` before turn-off and before each retry
  (up to N retries) if lights are still reporting ON or unavailable. If any
  listed light is `on` with `last_changed` at or after the estimated first
  automatic-off timestamp plus a 2 s margin, verify treats it as a re-on
  (regardless of how it was turned back on — wall switch, dashboard, or dimmer
  automation), stops without retrying, clears `auto_tag_lights`, resets
  `lights_verify_attempts`, and leaves the light ON. (Compare `occupied_on`
  below, which derives its cutoff from the active verify timer's latest off
  attempt + 2 s.) The 2 s margin prevents Home Assistant's whole-second timer
  rounding from misclassifying a light that was already ON before a missed off as
  a re-on; as a trade-off, turning a light back on within ~2 s of the automatic
  off gets one retry off. Note: a light recovering from `unavailable` or
  `unknown` to `on` inside the verify window also gets a recent `last_changed`,
  so verify cannot distinguish recovery from a re-on; `auto_tag_lights` is
  cleared, `lights_verify_attempts` is reset, retries stop, and the light stays
  ON until the next `occupied` → `vacant` cycle.
- **Lights on-verify (v3.6.0, opt-in, default disabled)** — when
  `lights_on_verify_enabled` is `true` and both `lights_on_verify_timer` and
  `lights_on_verify_attempts_helper` are configured (otherwise behavior is
  identical to v3.5.1):
  - When `occupied_on` actually sends lights ON (`_lights_to_turn_on` non-empty,
    either via `light.turn_on` or `lights_on_script`), it starts
    `lights_on_verify_timer` (default `5 s`), sets `on_verify_attempts` to `1`
    (check 1 pending), and turns `auto_tag_lights` `on` (if set) in that order
    before the service call (restart-safe under `mode: restart`, keeping pending
    state durable even if a run is interrupted before its check writes, and
    preserving ownership even if a blocking turn-on call outlasts
    `lights_on_verify_delay`). Encoding: `0` = no pending cycle (confirmed or
    idle); `1..lights_on_verify_retries + 1` = check `L` pending;
    `lights_on_verify_retries + 2` = failed.
  - When `lights_on_verify_timer` finishes while `occupied_effective` is `on`
    (`lights_on_verify_done`) and `on_verify_attempts` has a valid value in
    `1..lights_on_verify_retries + 1` (at `0`, `retries + 2`, or an invalid
    state, a stray timer event does nothing), the blueprint uses one cutoff for
    the whole verify
    cycle: `occupied_effective`'s `last_changed` (the start of the current
    occupancy; `occupied_on` runs after `on_debounce`, so every turn-on of the
    cycle is after it), falling back to `floor(leg_end) - leg_length`
    (`leg_end` from `trigger.event.data.finished_at`, else
    `trigger.event.time_fired`, else `now()`; `leg_length` is
    `lights_on_verify_delay` for check 1 when `on_verify_attempts <= 1`, else
    `lights_on_verify_retry_interval` — even after a `1 s` re-arm, the
    fallback leg length remains `lights_on_verify_delay` or
    `lights_on_verify_retry_interval`, not `1 s`) only if `occupied_effective`'s
    `last_changed` is missing. Each
    entity in `lights` is checked against that cutoff: confirmed if `on`, or
    `off` with `last_changed >= cutoff`. Because the cutoff stays anchored to
    occupancy start across retries, a light a person turns off after an initial
    turn-on stays confirmed and excluded on every later check of the cycle.
  - If all listed lights are confirmed, `on_verify_attempts` is reset to `0` and
    any prior on-verify failure notification is dismissed. (If `occupied_on`
    finds all listed lights already `on`, it also dismisses the notification and
    resets `on_verify_attempts` to `0`.)
  - If unconfirmed lights remain and automatic control is no longer allowed
    (`override_ok` false, `lights_control_enabled` false,
    `lights_ok_to_turn_on` false, or in-bed suppression applies), it stops with
    no retry and no notification, leaving `on_verify_attempts` as is (`>= 1`).
  - Otherwise, while `attempts <= lights_on_verify_retries` (default `2`), it
    sets `on_verify_attempts` to `attempts + 1`, restarts
    `lights_on_verify_timer` (`lights_on_verify_retry_interval`, default `10 s`),
    turns `auto_tag_lights` `on` (if set and currently `off`) before the service
    call, and retries **only** the unconfirmed lights (passing `reason:
    on_verify_retry` when `lights_on_script` is used).
  - When retries run out (`attempts >= retries + 1`), `on_verify_attempts` is
    set to `retries + 2` (`"failed"`) and, if `lights_on_verify_notify` is
    `true` (default), `persistent_notification.create` posts a notification with
    a stable per-automation `notification_id` naming the automation and each
    unconfirmed light (dismissed on the next confirmed turn-on).
  - If a pending check (`on_verify_attempts` in `1..retries + 1`) is
    interrupted while `occupied_effective` is `on` and `lights_on_verify_timer`
    is no longer active, a single re-arm step as the **last** top-level action
    (after the main `choose`, including fan-on and cooldown steps, reading live
    timer and attempts state) re-arms `lights_on_verify_timer` for `1 s` for
    every trigger except `lights_on_verify_done`, vacancy triggers
    (`vacancy_began`, `lights_off`, `manual_hold_release`), and `ha_start`.
    `occupied_on` is eligible for this final re-arm when it did not start a new
    cycle (a started cycle already has `lights_on_verify_timer` active). Placing
    the
    re-arm last keeps the `1 s` handler restart from cutting off fan-on or
    cooldown steps in the same run. `ha_start` does **not** re-arm
    `lights_on_verify_timer`, because Home Assistant startup resets every
    entity's `last_changed` (in varying order) and a re-armed check could
    falsely confirm a still-off light; the pending `on_verify_attempts` value
    remains (suppressing `manual_off_hold`, erring toward light on) until the
    next non-excluded trigger re-arms it or the cycle ends. Configure
    `lights_on_verify_timer` with `restore: false` for the same reason so a
    timer active before a restart stays `idle` after startup instead of firing
    against reset `last_changed`.
  - Pending or failed on-verify (when enabled and configured:
    `lights_on_verify_timer` active, `on_verify_attempts != 0`, or either helper
    missing a valid value) prevents `manual_off_hold` so quick re-entry after
    vacancy still turns lights on. Both vacancy guards (`vacancy_began` and the
    `lights_off_delay` 0 immediate path) and the timer cancel at the top of
    `occupied_on` cancel `lights_on_verify_timer` while leaving
    `on_verify_attempts` as is. `on_verify_attempts` resets to `0` only in
    `lights_off`, `manual_hold_release` clear, `occupied_on` (when all listed
    lights are already `on`), confirmed `lights_on_verify_done`, and startup
    cleanup.
  - **Accepted limits (on-verify):**
    - A check stopped because automatic control is no longer allowed
      (`override_ok`, `lights_control_enabled`, `lights_ok_to_turn_on`, or
      in-bed suppression) leaves `on_verify_attempts` pending
      (`1..retries + 1`), so a later non-excluded trigger while the room stays
      occupied can re-arm and retry the lights once automatic control is allowed
      again.
    - With on-verify on, `auto_tag_lights` is set before the turn-on call,
      while fan-on and cooldown steps still run after the call; if a turn-on
      call blocks past `lights_on_verify_delay` and `lights_on_verify_done`
      restarts the run, those post-call fan and cooldown steps can be skipped
      for that entry.
    - An occupancy recovery (`unavailable` → `on`) re-runs `occupied_on` and
      moves `occupied_effective`'s `last_changed` cutoff forward, so a light a
      person turned off earlier in the cycle can be retried (v3.5.1 also turned
      it back on in that case).
    - A light that comes on late after a failed on-verify leaves
      `on_verify_attempts > 0`, so a person's off during that occupancy cycle
      does not hold until the next cycle (the late light still turns off at
      `lights_off`).
    - Lights reporting `unavailable` or `unknown` at the check count as not
      confirmed and are retried/notified.
    - A light transitioning `unavailable` → `off` inside the verify window gets
      `last_changed >= cutoff` and counts as confirmed.
    - Because the cycle cutoff is anchored to `occupied_effective`'s
      `last_changed` (occupancy start), a light changed during the `on_debounce`
      window before the turn-on already has `last_changed >= cutoff` and counts
      as person-owned (confirmed).
- **Lights claim** — `lights_claim_if_already_on` (default `true`): when no
  automatic off is in flight (`auto_off_in_flight` false: neither `soft_off_timer`
  nor `lights_verify_timer` is active, or just finished with its finish step not
  yet run — `idle` under 5 s ago with `auto_tag_lights` still `on`, or
  time-only if `auto_tag_lights` is unset) and
  `lights_claim_if_already_on` is `true`, the blueprint claims ownership
  (`auto_tag_lights`) of lights that are already `on` without re-sending
  `light.turn_on` or `lights_on_script`, preserving existing brightness (only
  off/non-on lights are turned on at the day/night level). When
  `auto_off_in_flight` is `true` (`soft_off_timer` or `lights_verify_timer`
  active, or either timer just finished and its finish step hasn't run yet —
  `idle` with `last_changed` under 5 s ago and `auto_tag_lights` still `on`,
  or time-only if `auto_tag_lights` is unset):
  - **Verify active (`lights_verify_timer` active, and not soft-off):** the
    blueprint derives the latest automatic off-command timestamp from the verify
    timer entity's own attributes (`floor(as_timestamp(finishes_at))` minus its
    running `duration` attribute, because Home Assistant publishes active timer
    `duration` as whole seconds while `finishes_at` can carry sub-second
    fractions and timer start is whole-second) and sets the person-on cutoff to
    `latest_off + 2 s`
    (matching the 2 s margin in `lights_verify_done`, though `occupied_on` uses
    the latest off attempt whereas `lights_verify_done` estimates from the first
    off). Any configured light entity whose own state is `on` with
    `last_changed` at or after that cutoff is treated as a person's re-on and
    kept without re-sending `light.turn_on` or `lights_on_script`, preserving its
    chosen brightness (note: because the configured entity's `last_changed` is
    checked, an `unavailable` → `on` recovery or a light group switching `on`
    after the cutoff is kept, while a group that was already `on` is restored);
    every other listed light (`off`, `unavailable`/`unknown`, or `on` since
    before the cutoff, such as a fading light or missed off) is restored at the
    day/night level. If `lights_claim_if_already_on` is `true` (or if any light
    is turned on by the run), `auto_tag_lights` is turned `on`; if
    `lights_claim_if_already_on` is `false` and every listed light was kept
    (nothing turned on by this run), `auto_tag_lights` is cleared so the person
    retains ownership. If `finishes_at` or `duration` is missing or unparseable,
    all listed lights are restored at the day/night level.
  - **Verify idle window (`lights_verify_recently_finished`, and not
    soft-off):** all listed lights are restored at the day/night level regardless
    of `lights_claim_if_already_on` (no per-light keep). When `auto_tag_lights`
    is configured, this window covers only the milliseconds between timer expiry
    and the finish handler, or a failed verify with
    `lights_off_keep_tag_on_failure`; when no `auto_tag_lights` helper is
    configured, the fallback window is time-only and covers the full 5 s after
    any verify finish, so a re-on handed back by a successful verify is still
    restored if occupancy returns within 5 s.
  - **Soft-off in flight (`soft_off_timer` active or recently finished):** all
    listed lights are restored to the day/night level regardless of
    `lights_claim_if_already_on` (unchanged; a 10% dim does not move
    `last_changed`).
  - **Cooldown with soft-off / off-verify (v3.6.1+):** configure
    `cooldown_timer` with `cooldown_duration` of at least 6 s (5 s guard window
    plus 1 s for whole-second timer truncation) whenever soft-off or off-verify
    is enabled; otherwise, leaving and returning within 5 s of an `occupied_on`
    timer cancel falls inside the 5 s recently-finished auto-off guard and can
    re-apply the day/night light level (startup config validation warns if
    unset or under 6 s). This is a mitigation, not a guarantee: if an
    `occupied_on` run is interrupted before starting cooldown, or across a Home
    Assistant restart, quick re-entry can still reach the 5 s window.
  Because each configured entity's state in
  `lights` is checked directly, a light group reporting `on` with only some
  member lights on counts as already on and is not turned on when no automatic
  off is in flight. Set `false` only if you want the automation to leave
  pre-existing light state alone when no automatic off is in flight (when
  `false`, `auto_off_in_flight` is `false`, and any light is already `on`, the
  ON branch is skipped completely).
- **Fan claim** — `fan_claim_if_already_on` (default `true`): same ownership
  semantics for both `fan_entity` and `fan_switches`. Set `false` to leave a
  pre-existing fan state unmanaged (when `false` and `fan_entity` or any entity
  in `fan_switches` is already `on`, both the immediate `occupied_on` and
  delayed `fan_on_delay_done` fan-on branches skip turn-on and `auto_tag_fan`).
- **Manual-off hold** — if you turn lights off while occupied they stay off until
  vacancy clears `auto_tag_lights`, then re-arm next occupancy. Hold requires
  `auto_tag_lights` on, no listed light `on`, `not auto_off_in_flight`
  (neither `soft_off_timer` nor `lights_verify_timer` is active or just finished
  with its finish step not yet run — `idle` with `last_changed` under 5 s ago
  and `auto_tag_lights` still `on`, or time-only if unset), and (when
  on-verify is enabled and configured) both on-verify helpers having valid
  values (not `unknown`/`unavailable`) with `lights_on_verify_timer` not active
  and `on_verify_attempts` at `0`. Checking that the
  timer just finished with its finish step not yet run (tag still on) closes
  both the soft-off-to-verify handoff race (occupancy returning between
  `soft_off_timer` going `idle` and `soft_off_done` arming `lights_verify_timer`)
  and the verify-expiry race (Home Assistant setting `lights_verify_timer`
  `idle` before `timer.finished` is dispatched), while ending the window
  immediately once the finish handler clears `auto_tag_lights` so a handed-back
  light is kept rather than overridden. Known limits:
  - **Verify disabled:** with `lights_off_verify_enabled` disabled (or
    `lights_verify_timer` unset), with or without soft-off, there is no
    in-flight signal after the final off command (`lights_off` or
    `soft_off_done` clears `auto_tag_lights` before turning lights off).
    Re-entry while a fading light still reports `on` can therefore skip
    relighting (leaving the room dark once the fade finishes, and holding if
    `lights_claim_if_already_on` re-claimed the light). Enable off-verification
    with `lights_verify_timer` for guaranteed re-entry recovery.
  - **HA restart mid-off:** after a Home Assistant restart mid-off, timers are
    reset to `idle` (not restored) while `auto_tag_lights` is restored; a light
    that then reads `off` holds like a person's off until the next vacant cycle
    (or startup cleanup) clears `auto_tag_lights`.
  Optional `manual_off_hold_release` (default `00:00:00`, disabled) clears `auto_tag_lights`
  earlier after vacancy only when no blocking entity is on, all lights are off,
  and none are `unavailable`/`unknown`, cancelling any active soft-off/verify
  timers and starting `fan_runon_timer` under the same conditions as the vacancy
  lights-already-off path (without turning lights off).
- **Top-level finish-event gating** — `lights_verify_done`, `soft_off_done`,
  `fan_runon_done` (all require `occupied_effective` `off`), and
  `fan_on_delay_done` (requires `occupied_effective` `on`) are gated in the
  top-level `conditions:` block so stale `timer.finished` events arriving right
  as occupancy flips cannot restart and cancel an in-flight occupancy-change run.
- **Blocking entities** — optional `blocking_entities` hold off vacancy-off
  actions while any blocker is ON. When a blocker turns OFF after the room has
  already been vacant for at least `lights_off_delay` (and all blockers are now
  OFF), the normal vacancy-off path runs immediately. When
  `manual_off_hold_release` is enabled and a blocker turns OFF while vacant
  between `manual_off_hold_release` and `lights_off_delay`, the manual-off hold
  release check runs immediately (clearing `auto_tag_lights` if lights are off,
  or leaving lights ON for `lights_off` at `lights_off_delay`).
- **Bed suppress** — if a bed sensor is configured and someone is in bed, occupancy
  re-assertion does not turn lights back on.
- **Light gating** — wire an external `binary_sensor` or `input_boolean` computed from lux, sun
  elevation, curtains, or season. Blueprint does not evaluate these inline.
- **Fan ON on occupancy** via `fan_on_delay_timer` (no blocking delay).
- **Fan run-on timer** after vacancy, with optional gate to hold the fan on while
  humidity or other conditions require it.
- **Fan vacancy gate** — wire an external `binary_sensor` (e.g. humidity threshold).
  OFF = hold fan on; ON = ok to turn off. When the gate clears while the room is
  already vacant the fan turns off automatically.
- **Auto-tag helpers** (`input_boolean`) track automation ownership of lights and fan
  for safe "only turn off what we turned on" behavior. For `auto_tag_fan`, a
  confirmed transition of the fan to `off` (not from `unknown`/`unavailable`,
  with all configured fan targets off) immediately clears `auto_tag_fan` and
  cancels an active `fan_runon_timer` (v3.7.2+), so a fan turned off manually
  while occupied or during run-on and then turned back on by hand is not
  turned off at vacancy. Leaving `auto_tag_fan` empty preserves legacy
  behaviour.
- **Fan manual-off hold (v3.8.0)** — a fan target switched off by hand (an
  `off` state with no automation parent) any time after occupancy starts, or
  within `fan_manual_off_window` (seconds, 0–600, default `60`) before it
  (this covers short occupancy dropouts), stays off until vacancy: neither
  the on-delay timer nor the immediate turn-on runs, and `auto_tag_fan` is
  not set. The next entry after vacancy, once the window has passed, starts
  the fan normally. Always on; `0` only covers offs since occupancy went on.
  Limits: an automation run by a trigger without context (plain time trigger)
  looks like a manual off; a fan coming back from `unavailable` to `off`
  looks like one too, as does an off reported more than about 5 s after the
  command, and any off in about the window's length after a Home Assistant or
  device-integration restart. Each only skips one automatic start.
- **Hook script payload (v3.1.0+, updated v3.3.0)** — when `lights_on_script` or
  `lights_off_script` is configured, `script.turn_on` passes `variables:` with
  WITB's resolved targets and profile settings (`lights`, `brightness_pct`,
  `transition`, `is_night`, `reason`, and since v3.2.0 `occupancy_entity` on
  ON; `lights`, `transition`, `reason`, and since v3.3.0 `occupancy_entity` on
  OFF).

#### Hook Payload Contract (`lights_on_script` / `lights_off_script`)

When `lights_on_script` is called (occupancy ON):

| Variable | Type | Source | Description |
|---|---|---|---|
| `lights` | `list[string]` | `!input lights` | Configured light entity IDs (hooks treat `[]`, `none`, or `''` as not supplied and use their configured `lights`; a non-empty list wins) |
| `brightness_pct` | `int` (0–100) | `light_brightness_pct` | Computed day/night brightness integer percent (0–100) |
| `transition` | `number` (seconds) | `transition_on_actual` | Computed day/night ON transition |
| `is_night` | `boolean` | `is_night` | Whether the night profile window is active |
| `reason` | `string` | `'occupied_on'` / `'on_verify_retry'` | Branch that triggered the call (`'on_verify_retry'` on v3.6.0+ on-verify retries) |
| `occupancy_entity` | `string` | `!input occupied_effective` | Effective occupancy `binary_sensor` entity ID (v3.2.0+; allows ON hooks to skip delayed light commands if the room went vacant during recovery) |

When `lights_off_script` is called (vacancy / cleanup OFF):

| Variable | Type | Source | Description |
|---|---|---|---|
| `lights` | `list[string]` | `!input lights` | Configured light entity IDs (hooks treat `[]`, `none`, or `''` as not supplied and use their configured `lights`; a non-empty list wins) |
| `transition` | `number` (seconds) | `!input transition_off` | Configured OFF transition |
| `reason` | `string` | Branch ID | One of `'vacancy_off'`, `'soft_off'`, `'verify_retry'`, `'startup_cleanup'` |
| `occupancy_entity` | `string` | `!input occupied_effective` | Effective occupancy `binary_sensor` entity ID (v3.3.0+; allows OFF hooks to yield delayed/retried light-off commands if the room becomes occupied again) |

Notes:
- **Hook fallback:** when the payload `lights` is empty (`[]`), `none`, or `''`, the hook uses its own configured `lights`; a non-empty list wins.
- **Already-on lights with `lights_on_script`:** when `lights` is non-empty and no automatic off was in flight at run start (neither `soft_off_timer` nor `lights_verify_timer` active, or `idle` under 5 s ago with its finish step not yet run — `auto_tag_lights` still `on`, or time-only if unset), only lights that are not currently `on` are passed in `lights` to `lights_on_script`; if all listed lights are already `on` (including a light group reporting `on` with only some members on), `lights_on_script` is not called (only `auto_tag_lights` is set when `lights_claim_if_already_on` is `true`; when `false` and no automatic off is in flight, the ON branch does not run if any light is already `on`). When `lights_verify_timer` is `active` (and `soft_off_timer` is not in flight) and its cutoff (`floor(as_timestamp(finishes_at)) - duration + 2 s`) can be derived, listed light entities whose own state is `on` with `last_changed >= cutoff` (including `unavailable` → `on` recoveries or a light group switching `on` after the cutoff; a group already `on` is restored) are kept and excluded from the `lights` payload (if none remain, `lights_on_script` is not called, and `auto_tag_lights` is cleared when `lights_claim_if_already_on` is `false`). During the verify recently-finished `idle` window, when `soft_off_timer` is in flight, or when the verify cutoff cannot be derived, all listed lights are passed to `lights_on_script` regardless of `lights_claim_if_already_on`. When `lights` is empty, WITB cannot inspect individual light states and calls `lights_on_script` as before.
- **WITB state tracking:** Users **must** list the room's lights in WITB's `lights` input even when hooks are used in order to start the normal vacancy shutoff, because the initial vacancy-off decision uses `any_light_on` from that list (otherwise `any_light_on` is `false` and the normal vacancy shutoff is skipped). Other paths can still call `lights_off_script`: the verify retry (`verify_retry`), including when a tracked light is `unknown` or `unavailable`, and startup cleanup (`startup_cleanup`), based on the `auto_tag_lights` auto-tag.
- The 10% soft-off warning step still calls `light.turn_on` directly on `lights` when `lights` is non-empty; `lights_off_script` is called at full off (`reason: soft_off`).

### `witb_plus_actions_lights.yaml` — lights-only variant (deprecated, v3.0.5)

> **Deprecated:** This lights-only variant is deprecated and gets no further fixes.
> Use `witb_plus_actions_lights_fan.yaml` (in this same folder) with fan targets
> and helpers left empty (`fan_entity`, `fan_switches`, `auto_tag_fan`, fan
> timers, etc.) and both `fan_turn_on_on_occupy` and `fan_turn_off_on_vacant`
> set to `false` (which only prevents fan-related startup Config Warnings; other
> startup validation checks still apply).
>
> **Migration:**
> 1. Change `use_blueprint.path` to
>    `witb_plus_actions_lights_fan/v3/witb_plus_actions_lights_fan.yaml`
>    (`blueprints/automation/witb_plus_actions_lights_fan/v3/witb_plus_actions_lights_fan.yaml`).
> 2. Leave fan targets and helpers empty (`fan_entity`, `fan_switches`,
>    `auto_tag_fan`, fan timers, etc.) and set both `fan_turn_on_on_occupy`
>    and `fan_turn_off_on_vacant` to `false` (both default to `true`; setting
>    them to `false` only prevents fan-related startup Config Warnings).
> 3. If soft-off (`lights_soft_off_enabled`) or off-verification
>    (`lights_off_verify_enabled`) is used, set `cooldown_timer` and set
>    `cooldown_duration` to at least 6 seconds (otherwise startup validation
>    posts a Config Warning).
> 4. Keep every other input as it is (same keys and defaults). New optional
>    inputs (`manual_off_hold_release` and the on-verify group
>    `lights_on_verification`) default to off or the previous behaviour.
> 5. Review `CHANGELOG_witb_plus_actions_lights_fan.md` from `3.0.8` to `3.7.0`
>    for behaviour changes, especially `3.5.0`, which keeps existing brightness.
> 6. After migrating, check for a `"WITB+ Actions: Config Warning"` persistent
>    notification after the next Home Assistant restart and fix anything it
>    lists. The config check runs only when Home Assistant starts and only if
>    `startup_cleanup` is on (default); reloading automations does not run it,
>    and if `startup_cleanup` is off, the check never runs.

> **Note:** The companion `witb_plus_actions_cleanup` blueprint is still recommended
> as belt-and-suspenders but is no longer the primary safety net in v3.

---

## 2. Package Helpers

**Reference template:** `witb_plus_actions_lights_fan_package_template.yaml`
**Generated output location:** `packages/`

Package files provide helper entities such as:

| Entity | Purpose |
|---|---|
| `input_boolean.<slug>_auto_lights_on` | Auto-tag for lights ownership |
| `input_boolean.<slug>_auto_fan_on` | Auto-tag for fan ownership |
| `input_boolean.<slug>_keep_on` | Blocking entity — prevents vacancy off |
| `timer.<slug>_actions_cooldown` | ON-debounce cooldown timer |
| `timer.<slug>_actions_soft_off` | **v3** — drives 15 s soft-off dim warning |
| `timer.<slug>_actions_lights_verify` | **v3** — drives post-off verify/retry delay |
| `timer.<slug>_actions_lights_on_verify` | **v3.6.0 (optional)** — drives post-on verify/retry delay (`restore: false` so it stays `idle` across restarts) |
| `timer.<slug>_actions_fan_runon` | Fan run-on countdown timer |
| `timer.<slug>_actions_fan_on_delay` | **v3** — drives fan on-delay without blocking |
| `input_number.<slug>_actions_brightness_day_pct` | Day brightness % |
| `input_number.<slug>_actions_brightness_night_pct` | Night brightness % |
| `input_number.<slug>_actions_verify_attempts` | **v3** — retry counter for verify cycle |
| `input_number.<slug>_actions_on_verify_attempts` | **v3.6.0 (optional)** — pending check / state counter for on-verify (`0`–`12`) |
| `input_number.<slug>_actions_fan_pct_day` | Fan speed % day |
| `input_number.<slug>_actions_fan_pct_night` | Fan speed % night |
| `input_number.<slug>_actions_fan_runon_minutes` | Fan run-on duration |
| `input_number.<slug>_actions_fan_on_delay_seconds` | Fan ON delay |
| `input_datetime.<slug>_actions_night_start` | Night window start |
| `input_datetime.<slug>_actions_night_end` | Night window end |
| `binary_sensor.<slug>_actions_cooldown_active` | Cooldown active indicator |
| `binary_sensor.<slug>_soft_off_active` | **v3** — soft-off dim warning active |
| `binary_sensor.<slug>_lights_verify_active` | **v3** — verify/retry active |
| `binary_sensor.<slug>_fan_runon_active` | Fan run-on active indicator |
| `binary_sensor.<slug>_fan_on_delay_active` | **v3** — fan on-delay active |
| `binary_sensor.<slug>_in_night_window` | Night window indicator |

Load packages with:

```yaml
homeassistant:
  packages: !include_dir_merge_named packages/
```

---

## 3. Generator Script

**File:** `blueprints/generate_witb_packages_templated.py` (shared generator; config in `rooms.yaml` next to this README)

Generates per-room helper package YAML files from the template. Does **not** generate automations — those are
created from blueprints in the HA UI. From the repo root:

```bash
python3 blueprints/generate_witb_packages_templated.py \
  --rooms "Office" \
  --key-suffix _witb_actions \
  --template blueprints/automation/witb_plus_actions_lights_fan/v3/witb_plus_actions_lights_fan_package_template.yaml \
  --out packages/witb_actions
```

The `--key-suffix _witb_actions` gives the package key `<slug>_witb_actions`, so it does not collide with the
occupancy package (`<slug>_witb`) for the same room. Feature blocks `lights`, `fan` and `night` can be removed per room
with `no_lights`, `no_fan` and `no_night` (see `blueprints/rooms.md`).

---

## 4. Typical Setup Flow

1. Run the `witb_plus/v4` (or `witb_transit_room/v2`) blueprint for the room to get `binary_sensor.<slug>_occupied_effective`.
2. Generate helpers via the script and reload/restart HA so all helpers exist.
3. Create an automation from **V3 WITB+ Actions - Lights + Fan** and wire:
   - `occupied_effective` → `binary_sensor.<slug>_occupied_effective`
   - `auto_tag_lights` → `input_boolean.<slug>_auto_lights_on`
   - `auto_tag_fan` → `input_boolean.<slug>_auto_fan_on`
   - `cooldown_timer` → `timer.<slug>_actions_cooldown`
   - `soft_off_timer` → `timer.<slug>_actions_soft_off`
   - `lights_verify_timer` → `timer.<slug>_actions_lights_verify`
   - `fan_runon_timer` → `timer.<slug>_actions_fan_runon`
   - `fan_on_delay_timer` → `timer.<slug>_actions_fan_on_delay`
   - `lights_verify_attempts_helper` → `input_number.<slug>_actions_verify_attempts`
   - (Optional on-verify) `lights_on_verify_timer` → `timer.<slug>_actions_lights_on_verify` (`restore: false`), `lights_on_verify_attempts_helper` → `input_number.<slug>_actions_on_verify_attempts` (no `*_active` binary sensor)
   - `night_start_helper` / `night_end_helper` → corresponding `input_datetime` helpers
   - `brightness_day_helper` / `brightness_night_helper` → `input_number.<slug>_actions_brightness_day_pct` / `_night_pct`
   - `fan_percentage_day_helper` / `fan_percentage_night_helper` → `input_number.<slug>_actions_fan_pct_day` / `_fan_pct_night`
   - `fan_runon_minutes_helper` → `input_number.<slug>_actions_fan_runon_minutes`
   - `fan_on_delay_seconds_helper` → `input_number.<slug>_actions_fan_on_delay_seconds`
   - `blocking_entities` → `input_boolean.<slug>_keep_on` (optional)
   - `light_gating_entity` → your external lux/sun gate (`binary_sensor` or `input_boolean`, optional)
   - `fan_vacancy_gate_entity` → your external humidity gate sensor (optional)
4. Verify in Developer Tools → Template that the `occupied_effective` sensor
   transitions correctly before testing lights/fan behavior.

---

## 5. Architecture Notes

**Why two blueprints (occupancy + actions)?**
WITB+ deliberately separates *occupancy inference* (WITB+ v4) from *action
orchestration* (Actions). This allows multiple action automations to subscribe
to the same occupancy sensor independently, and keeps each blueprint focused on
one concern.

**Why fully event-driven in v3?**
v2 used blocking `delay:` steps for soft-off, verify, and fan on-delay. With
`mode: restart`, any mid-sequence kill lost the cleanup work. v3 replaces all
blocking delays with dedicated timers — each timer expiry fires a new automation
run that completes in milliseconds. Under `mode: restart`, any service call is
still a point where a run can be cancelled; since v3.0.8, a zero `lights_off_delay`
disables `vacancy_began` and folds its fan steps into `lights_off` so the two
vacancy triggers cannot collide, and the cleanup blueprint remains recommended as
belt-and-suspenders.

**Why external gating?**
Lux evaluation and humidity hold logic are handled in dedicated automations that
write their verdict to a binary_sensor (an input_boolean also works for the light gate). This keeps Actions simple and testable —
you can force the gate ON/OFF manually in the UI to test lighting behavior
independently of ambient conditions.

---

## Summary

| Blueprint | Role | Instance count |
|---|---|---|
| `witb_plus/v4` | Occupancy inference | One per room |
| `witb_plus_actions_lights_fan` | Light + fan control | One per room |
| `witb_plus_actions_lights` | Light-only control **(deprecated)** | Deprecated — use `witb_plus_actions_lights_fan` with empty fan targets/helpers and `fan_turn_on_on_occupy` / `fan_turn_off_on_vacant` set to `false` (prevents fan-related startup Config Warnings; see migration steps) |
| `witb_plus_actions_cleanup` | Tag stuck-ON recovery (optional; 1.0.1 allows an empty fan or lights side) | One per room |

## v3 vs v2 Helper Differences

New helpers added in v3 (must regenerate packages from v3 template):

| New Helper | Replaces |
|---|---|
| `timer.<slug>_actions_soft_off` | blocking `delay: 15s` in soft-off sequence |
| `timer.<slug>_actions_lights_verify` | blocking `delay:` in verify/retry loop |
| `timer.<slug>_actions_fan_on_delay` | blocking `delay:` for fan on-delay |
| `input_number.<slug>_actions_verify_attempts` | in-memory counter (lost on restart) |
