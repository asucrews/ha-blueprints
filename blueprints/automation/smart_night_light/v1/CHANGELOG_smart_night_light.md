# CHANGELOG — Smart Night Light

## v1.10.0 — 2026-12-15 — Cycle-end and window-end flash coordination (#81)

- **Cycle-end coordinator wait:** when `coordinate_with_automation` is set, available, and currently running (`current > 0`) while `light_entity` is `on` at motion cycle end, wait for it to finish (bounded by `30 s` and the existing `safety_timeout` deadline) before evaluating `still_owned` and `window_reached` — preventing a flash alert's temporary colour from masking an automation-owned light during both normal cycle turn-off and motion-to-always-on handover.
- **Post-wait off re-check:** if `light_entity` turns `off` during the cycle-end wait, the cycle stops immediately without sending `light.turn_off` or `light.turn_on`.
- **Always-on window-end wait:** on `window_end` when the always-on window is enabled and `light_entity` is `on`, wait up to `30 s` if `coordinate_with_automation` is available and running before re-checking `is_state(light_entity, 'on')` and `owned_always_on` (or `always_on_end_turns_off_any`), preventing a running flash from masking `owned_always_on` or restoring the light mid-turn-off. (`ha_start` and `automation_reloaded` recovery outside the window keeps `v1.9.0` behaviour.)
- Empty `coordinate_with_automation` preserves `v1.9.0` behaviour.
- **Known limit:** waiting for a running coordinator at motion cycle end or `window_end` can extend the light's on time by up to `30 s` (still capped by `safety_timeout` at motion cycle end).

## v1.9.0 — 2026-12-15 — Optional turn off any level at window end (#78)

- **Added:** Optional boolean input `always_on_end_turns_off_any` ("Turn off any level at window end", default `false`) in the Always-On Window section.
- When `true`, the `window_end` trigger (and the existing dropped `window_end` cleanup paths in the motion cycle and always-on turn-on/helper-update loops) turns off an `on` light even if brightness or colour was changed manually during the window, and its `light.turn_off` retry loop stops on `off` or after 4 sends instead of stopping on lost ownership. If the light is already `off`, nothing is sent.
- `ha_start` and `automation_reloaded` outside the window keep the owned-only rule (`owned_always_on`) so a restart or reload during the day does not switch off a manually controlled light.
- Default `false` preserves `v1.8.0` behaviour.
- **Known limit:** with `always_on_end_turns_off_any` on, if Home Assistant is down across the window end, a manual level stays on until the next window end.

## v1.8.0 — 2026-12-14 — Guard and retry light commands (#64)

- Light commands (`light.turn_on` / `light.turn_off`) no longer stop the run when a device does not respond (`continue_on_error: true`).
- Each light command is resent up to 3 times (4 sends total), `2 s` apart, until the light reports the expected `on` or `off` state (stopping as soon as the state matches).
- **Manual-override protection:** `light.turn_off` retries recompute ownership from live state and stop immediately if the light leaves the automation's brightness/colour tolerance, so a manual adjustment during the `2 s` wait is not turned off.
- **Always-on window-end protection:** always-on `light.turn_on` retries stop if the always-on window ends while waiting, and a post-wrapper check turns off an always-on-owned light if the `window_end` trigger was dropped by `mode: single` during the wait.
- **Known limit:** the retry check verifies `on`/`off` state only, not brightness or colour temperature. A `light.turn_on` on an already-on light (a motion-to-always-on handover or an always-on helper update) passes after one send even if the level change failed, and downstream ownership checks treat the unchanged level as manual.

## v1.7.0 — 2026-12-12 — Optional flash coordination

- Added `coordinate_with_automation` (default empty). Following motion/recovery and always-on start commands,
  an available running/recent coordinator permits one target-level correction after it finishes.
- Wait at most 30 seconds, capped by safety and always-on boundaries (the always-on path also waits up to 5 seconds
  inside that deadline for an asynchronous `on` report). Skip correction after timeout, loss of availability,
  an off light or an expired deadline; retain ownership-based cleanup at a crossed window end.
- Explicit trade-off and known limits: manual adjustments within a qualifying correction window can be overwritten once;
  always-on helper changes during the coordination wait are dropped (`mode: single`), so a stale correction or missed end
  helper change can leave the light on past window end; and an `on_time` shorter than the coordination wait delays
  turn-off until coordination finishes or times out (within `safety_timeout` and always-on boundaries).
  Empty input preserves previous behavior. This is best-effort mitigation; commands and reports can still race.

## v1.6.0 — 2026-12-10 — Optional night gate (#57)

- **Added:** Optional night gate in Optional Gating: `night_gate_enabled` ("Use night gate", default off) and `night_entity` (sun entity, default `sun.sun`). When on, a fresh motion cycle (`motion`, or `dark` while motion is `on`) starts only while the night entity is not `above_horizon`. Default behaviour is unchanged.
- Fails open: an unknown, unavailable, missing or empty night entity counts as night, like unknown illuminance counting as dark.
- The gate only blocks new turn-ons. A cycle already running finishes normally when night ends; the always-on window and recovery of an already-on light are not gated.
- **Known limit:** the gate starts nothing when night begins. If motion and darkness are already on at sunset, the light turns on at the next motion `on`; the `dark` trigger does not fire again while illuminance stays low.

## v1.5.2 — 2026-12-10 — Minimum Home Assistant 2026.12.1 (#56)

- Minimum Home Assistant version raised to 2026.12.1 (`min_version`). No behaviour change.

## v1.5.1

- **Fix:** Renamed the `trigger_variables` entry `lux_threshold` to `lux_threshold_typed` so it does not collide with `variables.lux_threshold` when Home Assistant merges `trigger_variables` and `variables` into one ordered dict (which previously caused `variables.lux_threshold` to evaluate before `lux_threshold_helper` and `lux_threshold_input`, resolving to `""` and falling back to `3 lx`). Updated the `dark` trigger fallback to `lux_threshold_typed | float(3)` and the motion-cycle lux gate fallback to `lux_threshold | float(lux_threshold_input | float(3))`.

## v1.5.0

- **Optional `input_number` helpers:** Added an optional `input_number` helper input directly below each of the 7 tunable settings (`lux_threshold_helper`, `brightness_pct_helper`, `color_temp_kelvin_helper`, `on_time_helper`, `cooldown_helper`, `safety_timeout_helper`, `always_on_brightness_pct_helper`). Existing typed inputs are renamed `<name> (fallback)` and remain the fallback when the corresponding helper is empty, non-numeric (`unknown`/`unavailable`), or out of range (for `color_temp_kelvin_helper`, also outside the light's `min_color_temp_kelvin`..`max_color_temp_kelvin` range).
- **Run-start resolution for motion cycles:** Resolved values are computed in top-level `variables` at run start, so changes made mid-cycle apply on the next cycle. Replaced all remaining direct tunable `!input` reads in actions with resolved variables.
- **Live lux trigger:** Updated the `dark` template trigger to read `lux_threshold_helper` live (via `trigger_variables`), with the motion-cycle lux gate reading the run-start resolved threshold.
- **Always-on window live helper updates:** Added `state_changed` event triggers (`id: ao_setting_changed`) for `always_on_brightness_pct_helper` and `color_temp_kelvin_helper`. Inside an active always-on window, when the light is `on` and still matches the always-on level computed from the old resolved values, the new always-on brightness and colour temperature are applied immediately. Outside the window, when the light is off, or when manually overridden, helper changes do nothing.
- **Docs & known limits:** Documented that recovery adoption on restart/reload matches the current resolved motion level (so a cut-off cycle is not adopted if the brightness or colour helper changed afterwards), and that always-on helper changes arriving during an active run or cooldown are dropped by `mode: single` (so the light may stay on past window end).

## v1.4.1

- **Docs & standards (#17):** Added a comment next to `mode: single` and a description line explaining why overlapping runs are dropped (ongoing motion is tracked inside the active loop, and dropped triggers during a cycle or cooldown are intentional).
- **Docs (#17):** Dropped the version suffix from the `KNOWN LIMITS` heading so it cannot drift across releases.

## v1.4.0

- Trigger when the room goes dark while motion is already `on`: a new template trigger (`id: dark`) fires when numeric `illuminance_sensor` drops to `<= lux_threshold` and holds for `3 s`.
- Outside the always-on window, `dark` while `motion_sensor` is `on` and `light_entity` has been `off` for at least `30 s` starts a fresh motion cycle when `enable_entity` is `on` and `extra_conditions` pass (same conditions as `motion`; `dark` does not adopt already-on lights in recovery).
- Inside an active always-on window, `dark` while `motion_sensor` is `on` and `light_entity` has been `off` for at least `30 s` turns the light on at `always_on_brightness_pct` (same as `motion` inside the window).
- Requiring `light_entity` to have been `off` for at least `30 s` prevents a lux drop from the light's own glow disappearing (when turned off manually or by another automation) from turning it right back on.
- `mode: single` is unchanged, so a `dark` trigger during an active cycle or post-off cooldown is dropped. The `3 s` hold ignores brief illuminance blips, and non-numeric illuminance (`unknown`/`unavailable`) does not fire the `dark` trigger (still counts as dark for the motion-trigger gate).

## v1.3.0

- Fix: a light could stay on indefinitely if its run was cut off (automation save/reload, entity rename, HA restart), because a new motion cycle required the light to be `off`. Seen on a loft night light that stayed on ~33 h after an entity rename reloaded the automation mid-cycle.
- Recovery: outside the always-on window (or with the window disabled), a light still `on` at the automation's motion level (`color_temp`, brightness `±3`, colour `±60 K`) is adopted on motion, HA start or `automation_reloaded` and runs the normal hold/turn-off cycle (no lux/enable/extra-condition check). Lights at other levels are still left alone.
- Always-on window (enabled only): a light left at the always-on level outside the window is turned off on HA start/reload, or switched to the motion level and cycled on motion; inside the window, a light left at the motion level is moved to the always-on level.
- HA start now waits up to 2 minutes for the light to report `on`/`off` before deciding what to do.

## v1.2.0

- Always-on window: also apply on `automation_reloaded`, so saving or reloading the automation after the window has started turns the light on and it stays on until the window end (removes the v1.1.0 known limit).
- Docs: Device Setup Note (blueprint description, Always-On Window section, README, docs page) now states the local routine must be disabled for the always-on window; with it enabled the device switches the light off ~100 s after motion clears, even inside the window.

## v1.1.0

- New optional **Always-On Window** input section (`always_on_enabled`, default off). During a daily window the light stays on at `always_on_brightness_pct` (default `10%`) and `color_temp_kelvin`, regardless of motion or illuminance.
- Window from `always_on_start` / `always_on_end` (defaults `21:00:00` / `06:00:00`, wraps past midnight; equal start and end disables it), optionally overridden by time-only `input_datetime` helpers `always_on_start_helper` / `always_on_end_helper` (invalid helper states fall back to the static times).
- Window start turns the light on (no lux check). Window end turns it off only if it is still `on` in `color_temp` mode at the always-on brightness (`±3`) and colour (`±60 K`); manual changes are left alone.
- Motion inside the window re-lights an `off` light at the always-on brightness with no timeout.
- A motion cycle running at the window start caps every wait at the window start and hands over to the always-on brightness instead of turning off (`mode: single` drops the window trigger while the cycle runs). A window start that falls inside the post-off cooldown is applied after the cooldown.
- Home Assistant restart inside the window waits up to 2 minutes for the light to become available, then turns it on.
- `enable_entity` also gates the always-on window; `lux_threshold` and `extra_conditions` apply to motion cycles only.
- Internals: pre-turn-on checks moved from top-level `conditions:` into a trigger-id `choose`, colour-temperature support and enable checks computed once as variables. Motion-cycle behaviour outside the window is unchanged.
- Known limit: saving/reloading the automation inside the window does not turn the light on until the next motion or window start.

## v1.0.0

Initial release.

- Motion-triggered night light automation (`mode: single`, `max_exceeded: silent`) with no helper entities required.
- Pre-turn-on gating: light must be `off`, support colour temperature with `color_temp_kelvin` within its supported Kelvin range (otherwise the automation does nothing), illuminance `<= lux_threshold` (with `unknown`/`unavailable` treated as dark), optional `enable_entity` `on`, and optional `extra_conditions`.
- Turns on with configurable `brightness_pct` (default `30%`), `color_temp_kelvin` (default `2200 K`), and `1 s` transition.
- Extends while motion continues via a level-based loop that waits for `motion_sensor` to be `off`, counts `on_time` (default `2 min`) from `motion_sensor`'s `last_changed` — even if motion already cleared during switch-on — and re-arms whenever motion leaves `off` (`not_to: "off"`), while holding the light until `safety_timeout` (default `30 min` from switch-on, minimum effective `10 s`) if motion becomes `unknown` or `unavailable`.
- Ends the cycle immediately whenever the light turns `off`, and preserves manual overrides based on observable light state: if `light_entity` is no longer `on` in `color_temp` mode within `±3` of target brightness and `±60 K` of target colour temperature, the automation leaves it alone.
- Post-off `cooldown` delay (default `5 s`) to avoid immediate re-triggers when turning off.
