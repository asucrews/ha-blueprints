# Smart Night Light

Implementation documentation for `smart_night_light.yaml` (`v1.10.0`).

## Source

- Blueprint: `blueprints/automation/smart_night_light/v1/smart_night_light.yaml`
- Blueprint README: `blueprints/automation/smart_night_light/v1/README_smart_night_light_v1.md`
- Changelog: `blueprints/automation/smart_night_light/v1/CHANGELOG_smart_night_light.md`
- Example: `examples/smart_night_light/hallway_automation.yaml`

## Scope

Replaces the built-in local motion/darkness routine on a night light with built-in motion and illuminance sensors (e.g. Third Reality 3RSNL02043Z) without requiring any helper entities or packages.

- **Does:** Turn the light on when motion triggers in a dark room (or when the room goes dark while motion is already `on`), keep it on while motion continues, turn it off after motion stays clear for the configured on-time (or when the safety timeout expires), apply a brief post-off cooldown, and preserve detected manual overrides outside the optional flash-correction window described below.
- **Also (v1.1.0, optional):** Keep the light on at a fixed brightness during a daily always-on window.
- **Does not:** Manage multi-room chaining, room occupancy helpers, or alert flashes.

## Min HA Version

`2026.12.1` (the features used need at least `2024.11.0`: it uses `triggers:`/`actions:` automation syntax and `color_temp` selector with `unit: kelvin`).

## Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `light_entity` | `entity` (`light`) | required | Night light entity to control |
| `motion_sensor` | `entity` (`binary_sensor`, `motion`) | required | Motion sensor that triggers and extends the cycle |
| `illuminance_sensor` | `entity` (`sensor`, `illuminance`) | required | Illuminance sensor checked before turn-on |
| `coordinate_with_automation` | `entity` (`automation`) | `""` | Optional flash coordination (startup correction plus cycle-end / `window_end` wait); allows one correction that can overwrite a manual adjustment during the overlap window |
| `lux_threshold` | `number` (`lx`) | `3` | Fallback maximum illuminance allowed to turn on (`unknown`/`unavailable` counts as dark) |
| `lux_threshold_helper` | `entity` (`input_number`, `lx`) | `""` | Optional helper overriding `lux_threshold` (`0–1000`) |
| `brightness_pct` | `number` (`%`) | `30` | Fallback brightness percentage applied on turn-on |
| `brightness_pct_helper` | `entity` (`input_number`, `%`) | `""` | Optional helper overriding `brightness_pct` (`1–100`) |
| `color_temp_kelvin` | `color_temp` (`kelvin`) | `2200` | Fallback colour temperature in Kelvin applied on turn-on |
| `color_temp_kelvin_helper` | `entity` (`input_number`, `K`) | `""` | Optional helper overriding `color_temp_kelvin` (`2000–6500` and within light's min/max) |
| `on_time` | `duration` | `00:02:00` | Fallback motion-clear hold time before turning off |
| `on_time_helper` | `entity` (`input_number`, `min`) | `""` | Optional helper overriding `on_time` (`> 0` and `<= 1440`) |
| `cooldown` | `duration` | `00:00:05` | Fallback post-off cooldown delay before the next run can start |
| `cooldown_helper` | `entity` (`input_number`, `s`) | `""` | Optional helper overriding `cooldown` (`0–3600`) |
| `safety_timeout` | `duration` | `00:30:00` | Fallback maximum cycle duration before turning off (minimum effective `10 s`) |
| `safety_timeout_helper` | `entity` (`input_number`, `min`) | `""` | Optional helper overriding `safety_timeout` (`> 0` and `<= 1440`) |
| `enable_entity` | `entity` (`input_boolean`) | `""` | Optional enable toggle; must be `on` if configured |
| `night_gate_enabled` | `boolean` | `false` | Use the night gate (`v1.6.0`) |
| `night_entity` | `entity` (`sun`) | `sun.sun` | Night gate entity; night means its state is not `above_horizon`; unknown, unavailable or missing counts as night |
| `extra_conditions` | `condition` | `[]` | Optional extra conditions checked before turn-on |
| `always_on_enabled` | `boolean` | `false` | Enable the daily always-on window |
| `always_on_start` | `time` | `21:00:00` | Window start (static fallback; wraps past midnight) |
| `always_on_end` | `time` | `06:00:00` | Window end (static fallback; equal to start disables the window) |
| `always_on_start_helper` | `entity` (`input_datetime`) | `""` | Optional time-only helper overriding the start |
| `always_on_end_helper` | `entity` (`input_datetime`) | `""` | Optional time-only helper overriding the end |
| `always_on_brightness_pct` | `number` (`%`) | `10` | Fallback brightness during the window (same `color_temp_kelvin`) |
| `always_on_brightness_pct_helper` | `entity` (`input_number`, `%`) | `""` | Optional helper overriding `always_on_brightness_pct` (`1–100`) |
| `always_on_end_turns_off_any` | `boolean` | `false` | Turn off an `on` light at window end even if manually adjusted (`v1.9.0`; `window_end` only, restart/reload stays owned-only) |

## Behavior

- **Mode:** `single` with `max_exceeded: silent` — ensures an active cycle and its post-off cooldown never overlap or restart (ongoing motion is tracked inside the loop, dropped triggers are intentional, and a window start during the cycle or cooldown is handled at handover or after cooldown).
- **Command guard & retry (`v1.8.0`):** Every `light.turn_on` and `light.turn_off` call sets `continue_on_error: true` so a non-responsive device does not abort the run, waits up to `2 s` for `light_entity` to reach the expected `on` or `off` state, and resends up to 3 times (at most 4 sends), stopping early as soon as the state matches. `light.turn_off` retries also stop if live ownership is lost (manual control wins), and always-on `light.turn_on` retries stop if the window ends (turning off an always-on-owned light if `window_end` was dropped while waiting).
- **Helper resolution (`v1.5.0`):** Each of the 7 tunable settings resolves at run start in top-level `variables` from its optional `input_number` helper when the helper input is a non-empty string, `states(helper)` is numeric, and the value is within the valid range (and within `min_color_temp_kelvin`..`max_color_temp_kelvin` for `color_temp_kelvin_helper`); otherwise it falls back to the typed input. Duration helpers (`on_time_helper`, `safety_timeout_helper` in minutes; `cooldown_helper` in seconds) are converted to seconds via `to_sec`.
- **Triggers:** `motion_sensor` transitions to `on` (`motion`); numeric `illuminance_sensor` stays `<= resolved lux_threshold` (live-read from `lux_threshold_helper` when configured and valid) for `3 s` (`dark`); `state_changed` events for `always_on_brightness_pct_helper` and `color_temp_kelvin_helper` (`ao_setting_changed`); always-on window start/end template triggers (`window_start`, `window_end`); Home Assistant start (`ha_start`); `automation_reloaded` event (`reloaded`). Actions dispatch on trigger id via `choose`.
- **Motion-cycle conditions** (outside the always-on window, on `motion`, or on `dark` while `motion_sensor` is `on` and `light_entity` has been `off` for at least `30 s`):
  1. `light_entity` is `off` (if already `on`, manual control is left alone).
  2. `light_entity` supports colour temperature (`'color_temp'` in `supported_color_modes`) and `color_temp_kelvin` is within its `min_color_temp_kelvin` to `max_color_temp_kelvin` range; otherwise the automation does nothing.
  3. `illuminance_sensor` numeric value `<= lux_threshold`, or `unknown`/`unavailable` counts as dark. Evaluated only before switching on so self-glow from the lit night light does not interfere.
  4. `enable_entity` is `on` (skipped if unset).
  5. Night gate (`v1.6.0`): if `night_gate_enabled` is on, `night_entity` is not `above_horizon` (unknown, unavailable, missing or empty passes).
  6. `extra_conditions` pass (if configured).
- **Actions:**
  1. Compute `target_brightness` (`round(brightness_pct * 2.55)`) and `target_kelvin` (`round(color_temp_kelvin)`), and convert `on_time` and `safety_timeout` durations to seconds.
  2. Call `light.turn_on` with `brightness_pct`, `color_temp_kelvin`, and `transition: 1`, and record `cycle_start` so `safety_timeout` (clamped to a minimum effective `10 s` to cover the `5 s` startup wait) caps the entire cycle from switch-on.
  3. Repeat until `safety_timeout` expires or `motion_sensor` is `off` with `now() - last_changed >= on_time`:
     - If `light_entity` is `off`, `stop` immediately (a light turned off by anything ends the cycle).
     - Wait via `wait_template` until `motion_sensor` is `off` (or `light_entity` is `off`), bounded by remaining `safety_timeout`. Because `wait_template` is level-aware, a short pulse that already cleared returns immediately, and `unknown`/`unavailable` motion is never treated as clear (holding the light until `safety_timeout` expires). Stop immediately if `light_entity` turned `off`.
     - Compute remaining `on_time` from `motion_sensor`'s `last_changed` (only when `off`), then wait up to `min(remaining on_time, remaining safety_timeout)` via `wait_for_trigger` for `motion_sensor` `not_to: "off"` or `light_entity` `to: "off"`. If `light_entity` turned `off`, `stop` immediately.
  4. Once the loop completes, check that `light_entity` is still `on` and at the automation's target state (`color_mode == 'color_temp'`, brightness within `±3` of `target_brightness`, and `color_temp_kelvin` within `±60 K` of `target_kelvin`). Any visible change in on/off, brightness, or colour is treated as a manual override and left alone; otherwise call `light.turn_off` with `transition: 1`, then wait `cooldown`.

## Always-On Window (v1.1.0, optional)

- **Start:** at the window start (or after a Home Assistant restart or an automation save/reload inside the window, once the light is available) turns `light_entity` on at `always_on_brightness_pct` and `color_temp_kelvin` if it is `off`. No lux check.
- **During:** motion (or going dark while motion is `on` and `light_entity` has been `off` for at least `30 s`, `v1.4.0`) re-lights an `off` light at the always-on brightness with no timeout. A motion cycle already running caps every wait at the window start and hands over to the always-on brightness instead of turning off.
- **End:** turns the light off only if it is still `on` in `color_temp` mode at the always-on brightness (`±3`) and colour (`±60 K`); manual changes are left alone, unless `always_on_end_turns_off_any` (`v1.9.0`, default `false`) is on — in which case `window_end` (and the existing dropped `window_end` covers in the motion cycle and always-on turn-on/helper-update loops) turns off an `on` light at any level and retries until `off` or 4 sends. `ha_start` and `automation_reloaded` outside the window always keep the owned-only rule. Normal motion cycles resume.
- **Live helper updates (`v1.5.0`):** inside an active window, when `ao_setting_changed` fires for `always_on_brightness_pct_helper` or `color_temp_kelvin_helper` while `light_entity` is `on` (and `light_supports_ct` and `enable_ok` pass), the light counts as owned if it matches the always-on level computed from the old values (resolving `trigger.event.data.old_state.state` with the same rules for the changed helper, and using the current resolved value for the other setting). If owned and the resolved setting changed, `light.turn_on` applies the new always-on brightness and colour temperature immediately; otherwise it does nothing.
- **Gating:** `enable_entity` gates the window too; `lux_threshold` and `extra_conditions` apply only to motion cycles.
- **Window edges** use template triggers that re-render at each minute start, so start/end fire within the first second of the configured minute.

## Recovery (v1.3.0)

If a run is cut off partway (automation save/reload, entity rename, Home Assistant restart), the light can be left on, and a new motion cycle never starts because it requires the light to be `off`.

- Outside the always-on window, or when the window is disabled, a light that is still `on` at this automation's motion level (`color_temp` mode, brightness within `±3` of the motion target, colour within `±60 K`) is adopted on motion, restart or reload and runs the normal hold/turn-off cycle. No lux, enable or extra-condition check applies, because it is the automation's own light. If motion has already been clear for `on_time`, it turns off right away.
- Lights at any other brightness or colour are treated as manual control and left alone.
- Only when the always-on window is enabled: a light left at the always-on level outside the window (a missed window end) is turned off on restart or reload, or switched to the motion level and cycled on motion. Inside the window, a light left at the motion level is moved to the always-on level.

## Dark During Motion (v1.4.0)

If the room goes dark while `motion_sensor` is already `on`, template trigger `dark` fires once numeric `illuminance_sensor` stays `<= lux_threshold` for `3 s`.

- Outside the always-on window, `dark` while `motion_sensor` is `on` and `light_entity` has been `off` for at least `30 s` starts a fresh motion cycle under the same conditions as `motion` (`light_entity` is `off`, `enable_entity` is `on`, `extra_conditions` pass). It does not trigger recovery of already-on lights.
- Inside an active always-on window, `dark` while `motion_sensor` is `on` and `light_entity` has been `off` for at least `30 s` turns `light_entity` on at `always_on_brightness_pct` (same as `motion`).
- Requiring `light_entity` to have been `off` for at least `30 s` prevents a lux drop from the night light's own glow disappearing when it turns off (for example, switched off manually or by another automation) from turning it right back on.
- The `3 s` hold filters brief sensor dips, `mode: single` drops `dark` triggers during an active cycle or post-off cooldown, and non-numeric illuminance (`unknown`/`unavailable`) never fires `dark`.

## Flash Coordination (v1.7.0, updated v1.10.0, optional)

An empty `coordinate_with_automation` preserves prior behavior. Otherwise, after a motion/recovery or always-on
start command, an available running coordinator or a valid run timestamp in the preceding 15 seconds qualifies.
Wait up to 30 seconds for completion, capped by the existing safety deadline and next always-on boundary (the
always-on path also waits up to 5 seconds within that deadline for an asynchronous `on` report). On
successful completion, correct a still-on light outside this run's target tolerance once. Missing/unavailable
coordinators, off lights, timeouts and expired deadlines skip correction. Window-end cleanup still respects
ownership if its trigger was dropped while this single-mode run waited.

At motion cycle end (including handover to the always-on window) and at `window_end`, if the light is `on`
and an available coordinator is currently running (`current > 0`), the run waits up to 30 seconds (still capped
by `safety_timeout` at motion cycle end) for it to finish before checking ownership or turning the light off
(`v1.10.0`). If the light turns `off` during that wait, the run ends without sending a command.

Manual adjustments made during this brief correction window can be overwritten. No-flash manual changes keep
the existing behavior. This is best-effort mitigation, not locking: a flash can begin after a check, and late
commands/reports can still race. Flash-coordination evaluation does not retry (only the underlying light commands retry in `v1.8.0`). Helper-change and handover commands do not start another
startup coordination wait.

## Device Setup Note

Turn off the device's built-in local routine before enabling this automation. Per the manual, any hub command pauses the built-in local routine for 12 hours, so Home Assistant should own the entire cycle rather than mixing device-local triggers with hub commands.

**Always-on window:** the local routine must be disabled for the window to hold. In practice the 12-hour pause is not reliable: with the routine still enabled, the device switches the light off on its own about 100 s after motion clears, even inside the window, and Home Assistant shows no automation or user behind that off. If the night light keeps turning off during the window, check that the local routine is disabled.

## Known Limits

- An external command during an active motion cycle that restores the exact same brightness and colour temperature (within the matching tolerance) is treated as still automation-owned. A `turn_on` that changes nothing while the light is already on (for example a group "all on" script) also counts as automation-owned, so the light still turns off at the end of the cycle.
- Recovery adoption on restart or reload matches the current resolved motion level. A light left on by a cut-off cycle after the brightness or colour helper changed is not adopted and stays on until it is turned off.
- An always-on helper change during an active run, cooldown, or the always-on flash-coordination wait (up to 30 s) is dropped (`mode: single`), and any coordination correction uses the run-start target; a stale level or missed end helper change can leave the light on past the window end.
- On a qualifying motion run, the hold loop starts after flash coordination (up to 30 s); if `on_time` is shorter than that wait, the light stays on until coordination finishes or times out (still capped by `safety_timeout` and the next always-on window start).
- If the coordinator is running at motion cycle end or always-on `window_end`, waiting for it to finish can extend the light's on time by up to 30 s (still capped by `safety_timeout` at motion cycle end).
- The night gate starts nothing when night begins. If motion and darkness are already on at sunset, the light turns on at the next motion `on`; the `dark` trigger does not fire again while illuminance stays low. The gate never ends a running cycle and does not apply to the always-on window or recovery.
- Command retry checks `on`/`off` state only, not brightness or colour temperature. A `light.turn_on` that changes level on an already-on light (such as a motion-to-always-on handover or an always-on helper update) passes the check after one send even if the level change failed; downstream ownership logic then sees a non-target level and treats it as manual.
- With `always_on_end_turns_off_any` on (`v1.9.0`), if Home Assistant is down across the window end, a manual level stays on until the next window end (restarts and reloads outside the window keep the owned-only rule).

## Setup Order

1. Disable the built-in local routine on the night light hardware.
2. Install `blueprints/automation/smart_night_light/v1/smart_night_light.yaml`.
3. Create an automation from `Smart Night Light (1.10.0)` and bind `light_entity`, `motion_sensor`, and `illuminance_sensor`.
4. Adjust fallback `lux_threshold`, `brightness_pct`, `color_temp_kelvin`, `on_time`, `cooldown`, or `safety_timeout` if needed, or point any of their optional `*_helper` inputs at `input_number` helpers.
5. Optional: enable the always-on window and set its start/end (or `input_datetime` helpers) and brightness (or `always_on_brightness_pct_helper`).
