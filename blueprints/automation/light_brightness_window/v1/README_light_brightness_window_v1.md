# Light Brightness Window v1

Automation blueprint that dims selected dimmable lights to a window brightness for a scheduled daily window (`window_start` to `window_end`) and restores pre-window state (or normal brightness) at window end. Works standalone or paired with WITB+ Actions using the room's shared night/day helpers.

## Files

- `light_brightness_window.yaml` — automation blueprint (`v1.1.0`, `min_version: 2024.11.0`).
- `CHANGELOG_light_brightness_window.md` — version history.

## What the Blueprint Does

- **Never turns an off light on:** Every `light.turn_on` and `scene.turn_on` targets only lights verified `on` in the same step. On/off-only lights (without brightness support) and `unavailable`/`unknown` lights are skipped.
- **Window boundaries (`window_start` / `window_end`):** Minute-resolution template triggers compare `now().strftime('%H:%M')` against resolved start/end times. `start > end` crosses midnight; `start == end` (or an unavailable/unknown configured time helper) disables the window as a no-op.
- **Snapshots & restore:** At `window_start`, creates one temporary scene per `on` dimmable light (`lbw_<automation_id>_<light_object_id>`) and deletes any stale scene for `off` lights. At `window_end` (when unblocked and unoccupied), restores `on` lights that have a snapshot with `scene.turn_on`, sets any remaining `on` lights without a snapshot to `normal_brightness`, and deletes the temporary scenes.
- **Mid-window turn-ons & manual holds:** Any selected light turning `off -> on` during the window is set to `window_brightness` immediately (skipped if already within `tolerance_pct` or set to a custom level by another automation). Brightness changes while already `on` do not trigger, so manual adjustments hold; if `occupancy_entity` is set and stays `off` for `empty_for`, `on` lights not at `window_brightness` (and not custom) are reapplied.
- **Outside-window fix (`outside_fix`):** When a light turns `off -> on` outside the window, waits `fix_delay` (default `1 s`) and sets `normal_brightness` under `any` (any non-normal level), `stuck` (only levels within tolerance of `window_brightness`), or does nothing under `off`.
- **Startup & reload reconcile (`ha_start`):** Fires on Home Assistant start and `automation_reloaded` (a reload resets `empty_for` and cancels any running `fix_delay`). Syncs `on_level_entities`; inside the window, lights that are `on` go to `window_brightness`, and outside it, the `outside_fix` rule runs — both light changes are deferred while the room is occupied.
- **Mode (`queued`, `max: 20`):** Queues concurrent runs (such as multiple lights turning on at once, boundaries, and helper/control changes) so events are handled in order rather than dropped.
- **Optional device turn-on levels (`on_level_entities`):** Scales target percentage to `[1, hi]` where `hi = max - 1` when `max >= 255` (avoiding the ZHA `255` "previous" sentinel) else `max` (e.g. `0–99` Inovelli `default_level_*`, avoiding `0`), skipping entities already at target or unavailable.
- **Controls (priority order):**
  1. `automation_override` ON → automation does nothing (reconciles when turned OFF).
  2. `blocking_entities` (any ON) → blocks light commands only; snapshots at start and on-level writes still run so restore remains possible when the last blocker clears.
  3. `respect_others` (default ON) → leaves lights alone when `context.parent_id` is present and brightness is outside tolerance of both window and normal levels, until turned off.
  4. Occupancy deferral (`occupancy_entity` ON) → defers light changes for already-on lights on boundaries, restart, override off, blocker release, and helper changes until `occupancy_empty` (`off` for `empty_for`). `off -> on` turn-ons are not deferred.

## Known Limits (v1.1.0)

- Dynamic scene snapshots (`scene.create`) do not survive a Home Assistant restart; after a mid-window restart, window end falls back to normal brightness.
- Scenes or scripts activated directly from the UI carry no `parent_id`, so they look like manual turn-ons. Use a blocking entity or trigger them from an automation.
- A snapshot level restored at window end (`scene.turn_on`) carries a `parent_id`, so if it is a custom level outside tolerance of window and normal brightness it is kept until the light turns off.
- If the window or normal brightness helper changes while the room is occupied, lights already on are not changed immediately; a light another automation left at the previous helper value counts as custom when the room later empties (or outside the window) and is kept until it turns off (its next turn-on uses the new level).
- A snapshot left over after a deferred window end (for example, a light switched off while occupied before the room empties) can be restored at a later `occupancy_empty` if that light is later turned back on at window brightness outside the window.
- Selected lights should be dimmable; on/off-only lights are skipped.
- With `outside_fix: any`, a scene or automation that turns a selected light on at another level outside the window is corrected to normal; use `stuck` or leave that light out of the list.
- Outside the window, `on_level_entities` hold `normal_brightness_pct`, so those devices no longer resume their last level outside the window; to undo, set the number back to its sentinel by hand.
- When pairing with WITB+ Actions, enable `use_night_profile` in WITB+ Actions and point both automations to the same helpers.

## Key Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `lights` | `entity` (`light`, multiple) | required | Dimmable lights to manage |
| `on_level_entities` | `entity` (`number`, multiple) | `[]` | Optional device turn-on level `number` entities |
| `window_start` | `time` | `"00:00:00"` | Static window start fallback |
| `window_end` | `time` | `"06:00:00"` | Static window end fallback |
| `window_start_helper` | `entity` (`input_datetime`) | `[]` | Optional helper overriding `window_start` |
| `window_end_helper` | `entity` (`input_datetime`) | `[]` | Optional helper overriding `window_end` |
| `window_brightness_pct` | `number` (`%`) | `20` | Static window brightness fallback (`1–100`) |
| `window_brightness_helper` | `entity` (`input_number`) | `[]` | Optional helper overriding `window_brightness_pct` |
| `normal_brightness_pct` | `number` (`%`) | `100` | Static normal brightness fallback (`1–100`) |
| `normal_brightness_helper` | `entity` (`input_number`) | `[]` | Optional helper overriding `normal_brightness_pct` |
| `occupancy_entity` | `entity` (`binary_sensor` / `input_boolean`) | `[]` | Optional room occupancy sensor for deferral/reapply |
| `empty_for` | `duration` | `00:05:00` | How long `occupancy_entity` must stay `off` before reapply/restore |
| `outside_fix` | `select` (`any`, `stuck`, `"off"`) | `any` | Outside-window `off -> on` correction mode |
| `fix_delay` | `number` (`s`) | `1` | Delay before evaluating `outside_fix` (`0–5 s`) |
| `transition` | `number` (`s`) | `1` | Transition duration for brightness/scene changes (`0–30 s`) |
| `tolerance_pct` | `number` (`%`) | `2` | Tolerance band (`±%`) to skip redundant commands (`0–15%`) |
| `respect_others` | `boolean` | `true` | Skip custom levels set with a `parent_id` |
| `automation_override` | `entity` (`input_boolean`) | `[]` | Optional full-automation pause toggle |
| `blocking_entities` | `entity` (`input_boolean` / `binary_sensor`, multiple) | `[]` | Optional blockers pausing light commands only |
| `extra_conditions` | `condition` | `[]` | Optional extra conditions |

## Setup

1. Import or install `blueprints/automation/light_brightness_window/v1/light_brightness_window.yaml` (`min_version: 2024.11.0`).
2. Create one automation instance per room or light group and select dimmable `lights`.
3. Configure static window/brightness values or link the four optional helpers (for WITB+ rooms, point them to `room_slug_actions_*` and keep `use_night_profile: true` in WITB+ Actions).
4. Optionally add `occupancy_entity`, `on_level_entities`, `automation_override`, and `blocking_entities`.
