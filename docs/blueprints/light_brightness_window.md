# Light Brightness Window

Implementation documentation for `light_brightness_window.yaml` (`v1.2.0`).

## Scope

Manages brightness across a selected list of dimmable `light` entities for one daily time window (`window_start` to `window_end`), then restores each light to its pre-window state (or `normal_brightness_pct` if no snapshot exists). One automation instance manages one group of lights or room.

- **Does:** Dim `on` lights at window start, save per-light pre-window snapshots (`scene.create`), apply window brightness when lights turn `off -> on` during the window, reapply window brightness when a room empties (if `occupancy_entity` is set), restore snapshots or set `normal_brightness_pct` at window end, optionally fix lights turning `off -> on` outside the window (`outside_fix`), optionally synchronize device turn-on level `number` entities (`on_level_entities`), and read shared helpers so standalone and WITB+ Actions rooms stay in sync.
- **Does not:** Turn `off` lights on, turn lights `off`, modify helper entities, control on/off-only (non-dimmable) lights, or manage multiple windows in a single instance (create a second instance for a second window).

## Source

- Blueprint: `blueprints/automation/light_brightness_window/v1/light_brightness_window.yaml`
- Family README: `blueprints/automation/light_brightness_window/README.md`
- Version README: `blueprints/automation/light_brightness_window/v1/README_light_brightness_window_v1.md`
- Changelog: `blueprints/automation/light_brightness_window/v1/CHANGELOG_light_brightness_window.md`
- Examples: `examples/light_brightness_window/witb_room_automation.yaml`, `examples/light_brightness_window/standalone_automation.yaml`

## Min HA Version

`2026.12.1` (the features used need at least `2024.11.0`: it uses `triggers:`/`conditions:`/`actions:` blueprint syntax and modern selector defaults).

## Inputs

### Lights & Turn-On Levels

| Input | Type | Default | Purpose |
|---|---|---|---|
| `lights` | `entity` (`light`, multiple) | required | Dimmable light entities to manage. Off lights are never turned on; on/off-only lights without brightness support are skipped. |
| `on_level_entities` | `entity` (`number`, multiple) | `[]` | Optional device turn-on level `number` entities (e.g. ZHA `number.*_on_level`, Inovelli `number.*_default_level_*`). |

### Window & Brightness Profile

| Input | Type | Default | Purpose |
|---|---|---|---|
| `window_start` | `time` | `"00:00:00"` | Static fallback window start time (used when `window_start_helper` is not configured). |
| `window_end` | `time` | `"06:00:00"` | Static fallback window end time (used when `window_end_helper` is not configured). |
| `window_start_helper` | `entity` (`input_datetime`) | `[]` | Optional helper overriding `window_start` (e.g. `input_datetime.room_slug_actions_night_start`). |
| `window_end_helper` | `entity` (`input_datetime`) | `[]` | Optional helper overriding `window_end` (e.g. `input_datetime.room_slug_actions_night_end`). |
| `window_brightness_pct` | `number` (`1–100`, step `1`, `%`) | `20` | Static fallback target brightness percentage during the window. |
| `window_brightness_helper` | `entity` (`input_number`) | `[]` | Optional helper overriding `window_brightness_pct` (e.g. `input_number.room_slug_actions_brightness_night_pct`). |
| `normal_brightness_pct` | `number` (`1–100`, step `1`, `%`) | `100` | Static fallback normal brightness percentage at window end (when no snapshot exists) and for outside-window correction. |
| `normal_brightness_helper` | `entity` (`input_number`) | `[]` | Optional helper overriding `normal_brightness_pct` (e.g. `input_number.room_slug_actions_brightness_day_pct`). |

### Occupancy & Reapply (optional)

| Input | Type | Default | Purpose |
|---|---|---|---|
| `occupancy_entity` | `entity` (`binary_sensor` or `input_boolean`) | `[]` | Optional room occupancy sensor (e.g. `binary_sensor.room_slug_occupied_effective`). Defers boundary/reconcile/helper-change light changes while `on` and triggers reapply/restore after `empty_for`. |
| `empty_for` | `duration` | `00:05:00` | How long `occupancy_entity` must remain `off` before reapplying window brightness or restoring deferred lights. |

### Behavior & Outside-Window Fix

| Input | Type | Default | Purpose |
|---|---|---|---|
| `outside_fix` | `select` (`any`, `stuck`, `"off"`) | `any` | Outside-window `off -> on` behavior: `any` sets any non-normal brightness to normal; `stuck` fixes only lights within tolerance of window brightness; `"off"` disables outside-window correction. |
| `fix_delay` | `number` (`0–5`, step `1`, `s`) | `1` | Seconds to wait after a light turns `off -> on` outside the window before checking and correcting brightness (lets WITB+ day commands land first). |
| `transition` | `number` (`0–30`, step `1`, `s`) | `1` | Transition duration in seconds passed to `light.turn_on` and `scene.turn_on`. |
| `tolerance_pct` | `number` (`0–15`, step `1`, `%`) | `2` | Tolerance (`±%`) when comparing `round(brightness / 2.55)` against target percentages. |
| `respect_others` | `boolean` | `true` | Preserves custom brightness levels (outside tolerance of both window and normal levels) on states with `context.parent_id` present, until the light turns off. |
| `boundaries_only` | `boolean` | `false` | When `true`, lights change only at window start (to window brightness) and window end (to normal brightness): no snapshots, and a light turning on, a restart or reload, override/blocker release and helper changes never change a light. On-level entities are still synced; `outside_fix` is ignored. |

### Controls & Gating (optional)

| Input | Type | Default | Purpose |
|---|---|---|---|
| `automation_override` | `entity` (`input_boolean`) | `[]` | Optional override helper; when `on`, the automation does nothing at all. Reconciles when turned `off`. |
| `blocking_entities` | `entity` (`input_boolean` or `binary_sensor`, multiple) | `[]` | Optional blockers; when any are `on`, light commands are blocked while snapshots and on-level writes still run. Reconciles when the last blocker turns `off`. |
| `extra_conditions` | `condition` | `[]` | Optional additional conditions checked before running actions. |

## Behavior

- **Mode:** `queued`, `max: 20`, `max_exceeded: silent` (queues concurrent multi-light turn-ons, boundaries, and helper/control triggers in order without dropping events; runs are short and re-evaluate state after dequeuing).
- **Triggers:**
  - `window_start` / `window_end`: minute-resolution template triggers comparing `now().strftime('%H:%M')` with resolved `HH:MM` start and end times. `start > end` crosses midnight; `start == end` or an `unknown`/`unavailable` configured time helper disables the window (`window_enabled_now` is `false`, boundary actions are disabled, and any run stops cleanly as a logged no-op).
  - `light_on`: `state` trigger on `lights` (`from: "off"`, `to: "on"`). Brightness changes while already `on` never trigger, so manual adjustments hold.
  - `occupancy_empty`: `state` trigger on `occupancy_entity` (`to: "off"`, `for: empty_for`), enabled only when `occupancy_entity` is configured.
  - `ha_start`: `homeassistant` `start` and `automation_reloaded` events to reconcile on startup or reload (a reload resets `empty_for` and cancels any running `fix_delay`).
  - `override_off` / `blocker_released`: `state` triggers (`to: "off"`) enabled when their inputs are non-empty.
  - `window_brightness_helper_changed` / `normal_brightness_helper_changed`: `state` triggers enabled when configured; ignore attribute-only and non-numeric updates.
- **Fresh-state guard evaluation:** At the start of `actions:`, runtime state (`override_ok_now`, `blockers_clear_now`, `is_occupied_now`, `window_enabled_now`, `is_in_window_now`, `y_pct_now`, `normal_pct_now`) is recomputed after dequeuing. Inside every loop and after `fix_delay`, override, blockers, occupancy (where applicable), and `is_state(light, 'on')` are re-checked immediately before each write (including between an awaited `scene.turn_on`/`light.turn_on` restore and `scene.delete`).
- **Window boundaries & snapshots:**
  - At `window_start`: writes `on_level_entities` to window brightness, takes one temporary snapshot per `on` dimmable light (`scene.create` with `scene_id: lbw_<auto_id_slug>_<light_object_id>`, deleting any stale scene for `off` lights), and dims `on` lights to window brightness if unblocked and unoccupied.
  - At `window_end`: writes `on_level_entities` to normal brightness, and if unblocked and unoccupied restores `on` lights with a snapshot via `scene.turn_on` (falling back to `normal_brightness` if no snapshot exists) and deletes temporary scenes.
- **Helper changes:**
  - Changing `window_start_helper` or `window_end_helper` takes effect at the next boundary.
  - Changing `window_brightness_helper` inside the window updates `on_level_entities` and (when unoccupied and unblocked) reapplies the new level to `on` lights, exempting lights still at `trigger.from_state` (`prev_y_pct`) from being treated as custom.
  - Changing `normal_brightness_helper` outside the window updates `on_level_entities` and (when unoccupied and unblocked) updates `on` lights that were at `trigger.from_state` (`prev_normal_pct`) and not custom to the new normal level. Inside the window, `on_level_entities` stay at window brightness until window end.
- **Startup & reload reconcile (`ha_start`):** Fires on Home Assistant start and `automation_reloaded`; syncs `on_level_entities`; inside the window, lights that are `on` go to `window_brightness`, and outside it, the `outside_fix` rule runs — both light changes are deferred while the room is occupied.
- **Verify and retry (`lbw_sent` / `lbw_pending`):** Each on-level `number.set_value` and each `light.turn_on` brightness write (window start, light turning on, outside-window fix, reconcile and restore without a snapshot) is recorded with its target and the time just before the call. After all other actions, if anything was recorded, the blueprint waits up to `verify_settle_s` (`5`, leaving at once when nothing is pending), then an entry is pending when the entity has a value and is off target (lights: `on`, `round(brightness / 2.55)` more than `max(tolerance_pct, 1)` from the target; numbers: `round(value)` differs) and its `last_updated` is older than the send (a failed device write leaves the state untouched; a newer state means someone else acted). After `verify_interval_s` (`60`) each pending entry is re-checked live immediately before its own send (state, availability, `last_updated`, the time and level helpers, the window side) and dropped for good, not re-sent, when the override is on, a blocker is on (lights), the room is occupied (deferred writes only), the window side flipped, the target level changed, or the entity no longer needs the write (for example a light that went off). The rest are re-sent with the same call, at most `verify_max_sends` (`4`) sends per entity. A light that is off is never sent, so verify never turns a light on. If something is still off target after the last send, one `warning` is written with `system_log.write` (logger `blueprints.light_brightness_window`). Snapshot restores (`scene.turn_on`) are not verified. The timing values are constants in the top-level `variables`, not inputs.
- **`boundaries_only`:** skips `scene.create`/`scene.delete` and treats `has_snapshot` as false (a leftover scene is never restored); `light_on` does nothing; `window_start` dims `on` lights and `window_end` sets them to normal (with the same override, blocker, `respect_others`, tolerance and occupancy guards, and the deferred `occupancy_empty` apply); `ha_start`, `override_off`, `blocker_released` and helper changes sync on-level entities only.
- **Every `light.turn_on` / `scene.turn_on`:** Every `light.turn_on` skips lights already within `tolerance_pct` of the target, and both `light.turn_on` and `scene.turn_on` target only lights checked `on` in the same step (skipping on/off-only and `unavailable`/`unknown` lights).

## CONTROLS Priority

1. **Automation Override (`automation_override` ON):** Automation does nothing at all — no light commands, no snapshots, and no `on_level_entities` writes. When turned `off`, `override_off` reconciles on-levels and (if unoccupied and unblocked) lights. If override was ON at window start, no snapshots were taken, so window end falls back to `normal_brightness_pct`.
2. **Blocking Entities (`blocking_entities`, any ON):** Blocks light commands only (dimming at start, restore at end, turn-on fix, room-empty reapply, helper-change light updates). Snapshots at window start and `on_level_entities` writes still run so snapshots remain available when the block ends. When the last blocker turns `off`, `blocker_released` reconciles (restoring kept snapshots outside the window if applicable).
3. **Respect Others (`respect_others` ON):** Leaves a light alone when its state has `context.parent_id is not none` and its current brightness percentage is outside `tolerance_pct` of both `window_brightness` and `normal_brightness`, until that light turns off. Lights left at `normal_brightness` or `window_brightness` by another automation (such as WITB+ Actions) are not custom and are managed normally.
4. **Occupancy Deferral (`occupancy_entity` ON):** Defers light changes for already-on lights at `window_start`, `window_end`, `ha_start`, `override_off`, `blocker_released`, and helper changes while occupied (snapshots at start and `on_level_entities` writes still run). Once `occupancy_entity` stays `off` for `empty_for`, `occupancy_empty` applies `window_brightness` (inside window) or restores `on` lights still at `window_brightness` from their snapshots / `normal_brightness` and deletes those restored scenes (outside window). The `off -> on` turn-on rule (`light_on`) is **not** deferred.

## Setup Order

1. Install `blueprints/automation/light_brightness_window/v1/light_brightness_window.yaml` in Home Assistant (`min_version: 2026.12.1`).
2. Create one automation per room or group of dimmable lights.
3. Select the dimmable `lights` (and optional `on_level_entities`).
4. Configure static fallback times/brightnesses, or point the four optional helper inputs at shared `input_datetime` / `input_number` helpers.
5. Optionally attach `occupancy_entity`, `automation_override`, `blocking_entities`, and `extra_conditions`.
6. Verify with a short test window and inspect the automation trace in Home Assistant.

## WITB Pairing

To keep a WITB+ room's lights in sync with WITB+ Actions without duplicating settings:

1. In **WITB+ Actions**, ensure `use_night_profile` is `true`.
2. Point this blueprint's four helper inputs at the room's existing WITB+ Actions helpers (one source of truth; this blueprint only reads them):
   - `window_start_helper` → `input_datetime.room_slug_actions_night_start`
   - `window_end_helper` → `input_datetime.room_slug_actions_night_end`
   - `window_brightness_helper` → `input_number.room_slug_actions_brightness_night_pct`
   - `normal_brightness_helper` → `input_number.room_slug_actions_brightness_day_pct`
3. Point `occupancy_entity` at `binary_sensor.room_slug_occupied_effective`.
4. Optionally point `automation_override` at the same override helper used by WITB+ Actions (`input_boolean.room_slug_actions_override`), and add any room scene/media blockers to `blocking_entities`.
5. Keep `fix_delay` at `1 s` (or higher if needed) so WITB+ Actions day-brightness commands land first when a light turns on outside the window.

## On-Level Entities

`on_level_entities` writes each device's hardware turn-on level so lights that are **off** at window start or window end turn on directly at the target brightness next time they are powered on, avoiding a bright-then-dim or dim-then-bright flash.

- **Supported examples:** ZHA `number.*_on_level` (`0–255`, where `255` means "previous level") and Inovelli `number.*_default_level_*` (`0–99`, where `0` means "previous level").
- **Sentinel handling:** Target percentages are scaled with `lo = 1`, `hi = max - 1` when `max >= 255` else `max`, and `value = clamp(round(pct / 100 * hi), lo, hi)`.
  - On a `0–255` entity (`hi = 254`): `1%` → `3`, `50%` → `127`, `100%` → `254`.
  - On a `0–99` entity (`hi = 99`): `1%` → `1`, `50%` → `50`, `100%` → `99`.
  - `0` and `255` are never written.
- **Unchanged & unavailable entities:** Writes are skipped if the entity already holds the target value or is `unavailable`/`unknown` (wrapped with `continue_on_error: true`).
- **Untouched settings:** ZHA `power_on_level` (`StartUpCurrentLevel`, used after a mains power loss) is a separate setting and is never modified.
- **How to undo:** Removing an entity from `on_level_entities` leaves its last written value in place. To restore "resume previous level" behavior, manually set the entity back to its device sentinel in Home Assistant (`255` on ZHA `on_level`, `0` on Inovelli `default_level_*`).

## Known Limits (v1.2.0)

- Dynamic scene snapshots (`scene.create`) do not survive a Home Assistant restart; after a mid-window restart, window end falls back to `normal_brightness_pct`.
- Scenes or scripts activated directly from the UI carry no `parent_id`, so they look like manual turn-ons and will be corrected on turn-on or room-empty reapply. Use a blocking entity or activate them from an automation.
- A snapshot level restored at window end (`scene.turn_on`) carries a `parent_id`, so if it is a custom level (outside tolerance of both window and normal brightness) it is kept until the light turns off.
- If `window_brightness_helper` or `normal_brightness_helper` changes while the room is occupied, lights already on are not changed immediately; a light another automation left at the previous helper value counts as custom when the room later empties (or outside the window) and is kept until it turns off (its next turn-on uses the new level).
- A snapshot left over after a deferred window end (for example, a light switched off while occupied before the room empties) can be restored at a later `occupancy_empty` if that light is later turned back on at window brightness outside the window.
- With `boundaries_only` on, an ordinary `occupancy_empty` event (the room empties after `empty_for`) can still apply window brightness inside the window or restore normal brightness outside it for lights that are not at the target, even if no boundary was deferred. Occupancy handling is kept on purpose; leave `occupancy_entity` empty if lights must change only at the two boundaries.
- A snapshot restore (`scene.turn_on`) is not verified: the snapshot level cannot be read back, so a failed restore is not retried.
- A group light can report its target right after a group command and re-sync its members later (changing `last_updated`), so verification of a group is weak. List the member lights to verify them; on-level entities are per device and verify fully.
- A light whose state is refreshed after a failed send (for example an unrelated attribute report) counts as changed and is not retried.
- A run that had to retry holds that automation's queue (`mode: queued`, `max: 20`) for up to about 3.5 minutes plus call timeouts; more than 20 triggers in that time are dropped silently.
- Selected lights should be dimmable; on/off-only lights without brightness support are skipped.
- With `outside_fix: any`, a scene or automation that turns a selected light on at another level outside the window is corrected to normal; use `stuck` or leave that light out of the list.
- Outside the window, `on_level_entities` hold `normal_brightness_pct`, so those devices no longer resume their last level outside the window; to undo, set the number back to its sentinel by hand.
- When pairing with WITB+ Actions, enable `use_night_profile` in WITB+ Actions and point both automations to the same helpers.
- A tiny race window exists between checking `is_state(light, 'on')` and executing `light.turn_on`/`scene.turn_on` if a light is physically switched off at that exact instant.

## Troubleshooting

- **Automation stops immediately with "Window disabled":** Either `window_start` equals `window_end`, or a configured `window_start_helper`/`window_end_helper` is `unknown`/`unavailable` (the blueprint intentionally refuses to fall back to static times when a configured helper is unhealthy).
- **Lights did not change at window start or end:** Check `automation_override` (must be `off`), `blocking_entities` (must all be `off`), `occupancy_entity` (boundary changes defer while `on` until `empty_for` elapses), and `extra_conditions`.
- **A scene activated from the dashboard gets overwritten:** UI activations have `context.parent_id == none`. Trigger the scene via a script/automation or toggle a `blocking_entities` helper while the scene is active.
- **Lights jumped back to `normal_brightness_pct` at window end instead of pre-window brightness:** Either Home Assistant restarted mid-window (losing temporary `scene.create` entities), `automation_override` was `on` at window start (no snapshots taken), or the light was `off` at window start.
- **Log line "Light Brightness Window (...) still not at target after the last send":** the listed entities did not reach the target (each shows its number of sends, at most 4) (the device did not apply the write, or it is offline). The line shows each entity with its current value and target. Check the device's availability and the integration log; the blueprint tries again at the next boundary or trigger.
- **A run takes minutes:** a write did not take and the verify is re-sending (up to 4 sends, 60 s apart). Read the trace's verify steps.
- **An on/off switch in `lights` never changes:** On/off-only lights lack dimming `supported_color_modes` and are intentionally skipped; remove non-dimmable entities from `lights`.
