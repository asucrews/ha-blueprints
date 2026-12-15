# Smart Night Light v1

Motion-activated night light automation with pre-turn-on illuminance gating, level-based motion-clear hold extension, state-based manual override detection, and a post-off cooldown — designed for a night light with built-in motion and illuminance sensors, e.g. Third Reality 3RSNL02043Z. No helper entities or packages are required; optional `input_number` helpers can override any tunable setting for dashboard control.

## Files

- `smart_night_light.yaml` — automation blueprint (`v1.10.0`).
- `CHANGELOG_smart_night_light.md` — version history.

## What the Blueprint Does

- **Trigger:** Fires when `motion_sensor` transitions to `on` (`motion`), or when numeric `illuminance_sensor` stays at or below the resolved `lux_threshold` (reading `lux_threshold_helper` live when configured and valid) for `3 s` (`dark`) while `motion_sensor` is `on`. Runs in `mode: single` with `max_exceeded: silent` so an active cycle and its post-off cooldown never overlap or restart (ongoing motion is tracked inside the loop and dropped triggers are intentional).
- **Helper resolution (`v1.5.0`):** Each of the 7 tunable settings has an optional `input_number` helper. When a helper is set, numeric, and within its valid range (and within the light's `min_color_temp_kelvin`..`max_color_temp_kelvin` range for colour temperature), it overrides the fallback typed input; otherwise (`""`, `unknown`, `unavailable`, or out of range) the fallback value is used. Motion cycles read the helpers at run start in top-level `variables`, so a mid-cycle change takes effect on the next cycle.
- **Conditions (before switching on):**
  - `light_entity` is `off` (if already `on`, manual control wins and nothing runs).
  - `light_entity` supports colour temperature (`'color_temp'` in `supported_color_modes`) with `color_temp_kelvin` within its `min_color_temp_kelvin` to `max_color_temp_kelvin` range; otherwise the automation does nothing.
  - `illuminance_sensor` is at or below `lux_threshold`; `unknown` or `unavailable` illuminance states count as dark. Checked only before switch-on so self-glow while lit never interferes.
  - `enable_entity` is `on` (when configured).
  - The night gate allows it (`v1.6.0`): when `night_gate_enabled` is on, `night_entity` (default `sun.sun`) must not be `above_horizon`; unknown, unavailable or missing counts as night.
  - `extra_conditions` pass (when configured).
- **Actions:**
  1. Turns on `light_entity` with `brightness_pct`, `color_temp_kelvin`, and `transition: 1`, anchoring `safety_timeout` (minimum effective `10 s`) at switch-on.
  2. Runs a level-based loop until `motion_sensor` has stayed `off` for `on_time` (counting from `motion_sensor`'s `last_changed`, including a short pulse that already cleared during switch-on) or `safety_timeout` expires:
     - Stops immediately if `light_entity` is `off` (a light turned off by anything ends the cycle).
     - Waits via a level-aware template until `motion_sensor` is `off` (or `light_entity` turns `off`), bounded by the remaining `safety_timeout`. Unknown or unavailable motion is never treated as clear, so it holds the light until `safety_timeout` expires.
     - Computes the remaining hold from `motion_sensor`'s `last_changed` (when `off`) and waits up to `min(remaining on_time, remaining safety_timeout)` for `motion_sensor` to leave `off` (`not_to: "off"`) or `light_entity` to turn `off`.
  3. At the end of the cycle, checks whether `light_entity` is still `on` and at the automation's target state (`color_mode == 'color_temp'`, brightness within `±3` of `round(brightness_pct * 2.55)`, and `color_temp_kelvin` within `±60 K` of `color_temp_kelvin`).
  4. Any visible change in on/off, brightness, or colour is treated as a manual override and left alone; otherwise turns `light_entity` off with `transition: 1` and waits `cooldown` before allowing another trigger. The optional flash-correction window below can overwrite a manual level before this cleanup check.
- **Command guard & retry (`v1.8.0`):** Every `light.turn_on` and `light.turn_off` call sets `continue_on_error: true` so a transient non-response does not stop the run. Each command waits up to `2 s` for `light_entity` to report the expected `on` or `off` state and resends up to 3 times (4 sends total), exiting immediately once the state matches. `light.turn_off` retries also stop if live ownership is lost (manual control wins), and always-on `light.turn_on` retries stop if the window ends (turning off an always-on-owned light if `window_end` was dropped while waiting).

## Always-On Window (v1.1.0, optional)

- **Start:** at the window start (or after a Home Assistant restart or an automation save/reload inside the window, once the light is available) turns `light_entity` on at `always_on_brightness_pct` and `color_temp_kelvin` if it is `off`. No lux check.
- **During:** motion (or going dark while motion is `on` and `light_entity` has been `off` for at least `30 s`, `v1.4.0`) re-lights an `off` light at the always-on brightness with no timeout. A motion cycle already running caps every wait at the window start and hands over to the always-on brightness instead of turning off.
- **End:** turns the light off only if it is still `on` in `color_temp` mode at the always-on brightness (`±3`) and colour (`±60 K`); manual changes are left alone, unless `always_on_end_turns_off_any` (`v1.9.0`, default `false`) is on — in which case `window_end` (and dropped `window_end` covers in the motion cycle and always-on turn-on loops) turns off an `on` light at any level and retries until `off` or 4 sends. `ha_start` and `automation_reloaded` outside the window always keep the owned-only rule. Normal motion cycles resume.
- **Live helper updates (`v1.5.0`):** inside an active window, changing `always_on_brightness_pct_helper` or `color_temp_kelvin_helper` (`ao_setting_changed`) checks whether an `on` light still matches the always-on level computed from the old resolved values (using `old_state.state` for the changed helper and the current resolved value for the other setting); if owned, the new always-on brightness and colour temperature are applied immediately. Outside the window, when the light is `off`, or when manually overridden, the change does nothing.
- **Gating:** `enable_entity` gates the window too; `lux_threshold` and `extra_conditions` apply only to motion cycles.
- **Window edges** use template triggers that re-render at each minute start, so start/end fire within the first second of the configured minute.

## Recovery (v1.3.0)

If a run is cut off partway (automation save/reload, entity rename, Home Assistant restart), the light can be left on, and a new motion cycle never starts because it requires the light to be `off`.

- Outside the always-on window, or when the window is disabled, a light that is still `on` at this automation's motion level (`color_temp` mode, brightness within `±3` of the motion target, colour within `±60 K`) is adopted on motion, restart or reload and runs the normal hold/turn-off cycle. No lux, enable or extra-condition check applies, because it is the automation's own light. If motion has already been clear for `on_time`, it turns off right away.
- Lights at any other brightness or colour are treated as manual control and left alone.
- Only when the always-on window is enabled: a light left at the always-on level outside the window (a missed window end) is turned off on restart or reload, or switched to the motion level and cycled on motion. Inside the window, a light left at the motion level is moved to the always-on level.

## Dark During Motion (v1.4.0)

If the room goes dark while `motion_sensor` is already `on` (for example, room lights are switched off while someone is present), a template trigger (`id: dark`) fires once numeric `illuminance_sensor` stays at or below `lux_threshold` for `3 s`.

- Outside the always-on window, `dark` while `motion_sensor` is `on` and `light_entity` has been `off` for at least `30 s` starts a fresh motion cycle under the same checks as `motion` (`light_entity` is `off`, `enable_entity` is `on`, `extra_conditions` pass). It does not adopt already-on lights in recovery.
- Inside an active always-on window, `dark` while `motion_sensor` is `on` and `light_entity` has been `off` for at least `30 s` turns `light_entity` on at `always_on_brightness_pct` (same as `motion`).
- Requiring `light_entity` to have been `off` for at least `30 s` ignores lux drops caused by the night light's own glow disappearing when it turns off (for example, switched off manually or by another automation), so it does not turn itself right back on.
- The `3 s` hold filters brief sensor dips, `mode: single` drops `dark` triggers during an active cycle or post-off cooldown, and non-numeric illuminance (`unknown`/`unavailable`) never fires `dark`.

## Flash Coordination (v1.7.0, updated v1.10.0, optional)

Set `coordinate_with_automation` to an alert/flash automation to mitigate mixed light levels after overlapping
commands. Leave it empty for the previous behavior. After a motion/recovery or always-on start command, an
available coordinator qualifies if it is running or its valid `last_triggered` is between 15 seconds before
that command and the current observation. The run waits up to 30 seconds for the coordinator to finish, capped
by the safety deadline or next always-on boundary (inside that deadline, the always-on path also waits up to
5 seconds for an asynchronous `on` report). If the light remains on outside this run's target tolerance,
it reapplies the target once. Off lights, unavailable coordinators, timeouts and expired deadlines receive no
correction. Existing ownership checks still decide cleanup, including a window end crossed while waiting.

At motion cycle end (including handover to the always-on window) and at `window_end`, if the light is `on`
and an available coordinator is currently running (`current > 0`), the automation waits up to 30 seconds
(still capped by the existing `safety_timeout` deadline at motion cycle end) for it to finish before checking
ownership or turning the light off (`v1.10.0`). If the light turns `off` during that wait, the run ends without
sending a command.

**Trade-off:** a genuine manual adjustment during that correction window can be overwritten once. Without a
qualifying flash, manual behavior is unchanged. This is best-effort mitigation, not a lock: a flash starting
after a check or late device reports can still race. Flash-coordination evaluation does not retry (separate from the `v1.8.0` light-command retry), and this does not establish the cause
of a mixed level. Helper-change and handover commands do not start another
startup coordination wait.

## Device Setup Note

Turn off the device's built-in local routine before enabling this automation. Per the manual, any hub command pauses the device's built-in local routine for 12 hours, so Home Assistant should manage the full motion/darkness cycle.

**Always-on window:** the local routine must be disabled for the window to hold. In practice the 12-hour pause is not reliable: with the routine still enabled, the device switches the light off on its own about 100 s after motion clears, even inside the window, and Home Assistant shows no automation or user behind that off. If the night light keeps turning off during the window, check that the local routine is disabled.

## Known Limits

- An external command during an active cycle that restores the exact same brightness and colour temperature (within the matching tolerance) is treated as still automation-owned. A `turn_on` that changes nothing while the light is already on (for example a group "all on" script) also counts as automation-owned, so the light still turns off at the end of the cycle.
- Recovery adoption on restart or reload matches the current resolved motion level. A light left on by a cut-off cycle after the brightness or colour helper changed is not adopted and stays on until it is turned off.
- An always-on helper change during an active run, cooldown, or the always-on flash-coordination wait (up to 30 s) is dropped (`mode: single`), and any coordination correction uses the run-start target; a stale level or missed end helper change can leave the light on past the window end.
- On a qualifying motion run, the hold loop starts after flash coordination (up to 30 s); if `on_time` is shorter than that wait, the light stays on until coordination finishes or times out (still capped by `safety_timeout` and the next always-on window start).
- If the coordinator is running at motion cycle end or always-on `window_end`, waiting for it to finish can extend the light's on time by up to 30 s (still capped by `safety_timeout` at motion cycle end).
- The night gate starts nothing when night begins. If motion and darkness are already on at sunset, the light turns on at the next motion `on`; the `dark` trigger does not fire again while illuminance stays low. The gate also never ends a running cycle and does not apply to the always-on window or recovery.
- Command retry checks `on`/`off` state only, not brightness or colour temperature. A `light.turn_on` that changes level on an already-on light (such as a motion-to-always-on handover or an always-on helper update) passes the check after one send even if the level change failed; downstream ownership logic then sees a non-target level and treats it as manual.
- With `always_on_end_turns_off_any` on (`v1.9.0`), if Home Assistant is down across the window end, a manual level stays on until the next window end (restarts and reloads outside the window keep the owned-only rule).

## Dashboard Helpers (optional, v1.5.0)

No helpers are required — every `*_helper` input defaults to `""` and falls back to the typed setting. If you want to adjust settings from a dashboard, add an `input_number` package (example for a generic hallway night light):

```yaml
input_number:
  hallway_night_light_lux_threshold:
    name: Hallway Night Light Lux Threshold
    min: 0
    max: 1000
    step: 1
    unit_of_measurement: lx
    mode: box
  hallway_night_light_brightness:
    name: Hallway Night Light Brightness
    min: 1
    max: 100
    step: 1
    unit_of_measurement: "%"
    mode: slider
  hallway_night_light_always_on_brightness:
    name: Hallway Night Light Always-On Brightness
    min: 1
    max: 100
    step: 1
    unit_of_measurement: "%"
    mode: slider
  hallway_night_light_color_temp_kelvin:
    name: Hallway Night Light Colour Temperature
    min: 2000
    max: 6500
    step: 100
    unit_of_measurement: K
    mode: box
  hallway_night_light_on_time:
    name: Hallway Night Light On-Time
    min: 1
    max: 1440
    step: 1
    unit_of_measurement: min
    mode: box
  hallway_night_light_cooldown:
    name: Hallway Night Light Cooldown
    min: 0
    max: 3600
    step: 1
    unit_of_measurement: s
    mode: box
  hallway_night_light_safety_timeout:
    name: Hallway Night Light Safety Timeout
    min: 1
    max: 1440
    step: 1
    unit_of_measurement: min
    mode: box
```

## Key Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `light_entity` | `light` | — | Night light entity to control |
| `motion_sensor` | `binary_sensor` (`motion`) | — | Motion sensor that triggers and extends the light |
| `illuminance_sensor` | `sensor` (`illuminance`) | — | Illuminance sensor checked before turn-on (`unknown`/`unavailable` counts as dark) |
| `lux_threshold` | `number` (`lx`) | `3` | Fallback maximum illuminance allowed to turn on (`unknown`/`unavailable` counts as dark) |
| `lux_threshold_helper` | `input_number` (`lx`) | `""` | Optional helper overriding `lux_threshold` (`0–1000`) |
| `brightness_pct` | `number` (`%`) | `30` | Fallback brightness percentage on turn-on |
| `brightness_pct_helper` | `input_number` (`%`) | `""` | Optional helper overriding `brightness_pct` (`1–100`) |
| `color_temp_kelvin` | `color_temp` (`kelvin`) | `2200` | Fallback colour temperature in Kelvin on turn-on |
| `color_temp_kelvin_helper` | `input_number` (`K`) | `""` | Optional helper overriding `color_temp_kelvin` (`2000–6500` and within light's min/max) |
| `on_time` | `duration` | `00:02:00` | Fallback motion-clear delay before turning off |
| `on_time_helper` | `input_number` (`min`) | `""` | Optional helper overriding `on_time` (`> 0` and `<= 1440`) |
| `cooldown` | `duration` | `00:00:05` | Fallback post-off cooldown delay |
| `cooldown_helper` | `input_number` (`s`) | `""` | Optional helper overriding `cooldown` (`0–3600`) |
| `safety_timeout` | `duration` | `00:30:00` | Fallback maximum on-time if motion never clears (minimum effective `10 s`) |
| `safety_timeout_helper` | `input_number` (`min`) | `""` | Optional helper overriding `safety_timeout` (`> 0` and `<= 1440`) |
| `enable_entity` | `input_boolean` | `""` | Optional enable toggle |
| `coordinate_with_automation` | `entity` (`automation`) | `""` | Optional bounded flash coordination (startup correction plus cycle-end / `window_end` wait); can overwrite a manual adjustment during the correction window |
| `night_gate_enabled` | `boolean` | `false` | Use the night gate: new motion cycles start only when `night_entity` is not `above_horizon` |
| `night_entity` | `entity` (`sun`) | `sun.sun` | Entity read by the night gate; unknown, unavailable or missing counts as night |
| `extra_conditions` | `condition` | `[]` | Optional additional conditions |
| `always_on_enabled` | `boolean` | `false` | Enable the daily always-on window |
| `always_on_start` | `time` | `21:00:00` | Window start (static fallback; wraps past midnight) |
| `always_on_end` | `time` | `06:00:00` | Window end (static fallback; equal to start disables the window) |
| `always_on_start_helper` | `input_datetime` | `""` | Optional time-only helper overriding the start |
| `always_on_end_helper` | `input_datetime` | `""` | Optional time-only helper overriding the end |
| `always_on_brightness_pct` | `number` (`%`) | `10` | Fallback brightness during the window (same `color_temp_kelvin`) |
| `always_on_brightness_pct_helper` | `input_number` (`%`) | `""` | Optional helper overriding `always_on_brightness_pct` (`1–100`) |
| `always_on_end_turns_off_any` | `boolean` | `false` | Turn off an `on` light at window end even if manually adjusted (`window_end` only; restart/reload stays owned-only) |

## Setup

1. Disable the device's built-in local routine on the night light.
2. Create an automation from `Smart Night Light (1.10.0)` in the Home Assistant UI (or YAML).
3. Bind `light_entity`, `motion_sensor`, and `illuminance_sensor`, and adjust fallback thresholds or timing as needed.
4. Optional: enable the always-on window and set its start/end (or point it at `input_datetime` helpers) and brightness, and bind any `input_number` dashboard helpers.
