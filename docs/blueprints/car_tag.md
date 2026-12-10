# Car Tag

Implementation documentation for `car_tag.yaml`. Two versions exist side by side:
- **`v2`** (`2.1.0`, current): opens on a BLE group edge or the car tag node coming online; no close timer.
- **`v1`** (`1.7.0`, legacy): documented in [Legacy v1](#legacy-v1-170) below.

## Source

- v2 blueprint: `blueprints/automation/car_tag/v2/car_tag.yaml`
  - README: `blueprints/automation/car_tag/v2/README_car_tag_v2.md`
  - Changelog: `blueprints/automation/car_tag/v2/CHANGELOG_car_tag.md`
- v1 blueprint (legacy): `blueprints/automation/car_tag/v1/car_tag.yaml`
  - README: `blueprints/automation/car_tag/v1/README_car_tag_v1.md`
  - Changelog: `blueprints/automation/car_tag/v1/CHANGELOG_car_tag.md`
  - Rules: `blueprints/automation/car_tag/v1/rules_car_tag.md`
  - Use cases: `blueprints/automation/car_tag/v1/use_cases_car_tag.md`
- Example: `examples/car_tag/car_tag_automation.yaml` (written for v1; it does not match v2 inputs)

## Scope (v2 2.1.0)

Opens the garage door when a powered BLE car tag appears, and optionally records whether the car parked near the garage.

- **Does:** Open `garage_door_cover` (only when it is exactly `closed`) when the `esphome_ble` group goes `off` -> `on`, or `wifi_backup_entity` (the tag node's Node Status, a primary trigger despite its name) goes `off` -> `on`; also on `unavailable` -> `on`, but only when the `ha_uptime_sensor` proves HA has been up longer than `restart_grace`. Ignore appearances when the tag was off or unavailable for less than `min_off_time`. Respect the `open_after`/`open_before` window. On tag loss, optionally set `car_home` from garage RSSI. Optionally notify `notify_target`.
- **Does not:** Close the door or run a close timer (use a separate auto-close automation), gate on a person entity, or let `car_home` or RSSI decide whether to open.

## Min HA Version (v2)

Not declared in the YAML.

## Inputs (v2)

| Input | Type | Default | Purpose |
|---|---|---|---|
| `esphome_ble` | `entity` (`binary_sensor`, multiple) | required | BLE tag group binary sensor(s); prefer one aggregate group per car |
| `garage_door_cover` | `entity` (`cover`) | required | Garage door cover to open |
| `wifi_backup_entity` | `entity` (`binary_sensor`) | `[]` | Node Status of the car tag node itself (in the car, not the garage BLE scanner); also a primary open trigger |
| `open_debounce` | `duration` | `0` s | Hold time on the opening transitions |
| `min_off_time` | `number` (`0-3600`, s) | `60` | The tag must have been off or unavailable this long before an appearance opens the door |
| `loss_delay` | `duration` | `5` s | Hold time on BLE `on` -> `off` before tag-loss handling (Node Status loss is immediate) |
| `ha_uptime_sensor` | `entity` (`sensor`) | `[]` | HA start timestamp or uptime in seconds; empty suppresses `unavailable` -> `on` opens |
| `restart_grace` | `number` (`0-1800`, s) | `120` | Grace after HA start for `unavailable` -> `on` reconnects |
| `car_home` | `entity` (`input_boolean`) | `[]` | Optional helper set on tag loss: on = parked near garage, off = left |
| `garage_rssi` | `entity` (`sensor`, multiple) | `[]` | Garage BLE RSSI sensors used for the parked estimate |
| `rssi_threshold` | `number` (`-100` to `-20`, dBm) | `-75` | Last RSSI at or above this marks parked |
| `rssi_max_age` | `number` (`10-600`, s) | `60` | Ignore RSSI not reported within this many seconds of the loss |
| `open_after` | `time` | `"00:00:00"` | Earliest time auto-open runs (`00:00:00` for both disables the window) |
| `open_before` | `time` | `"00:00:00"` | Latest time auto-open runs |
| `notify_target` | `text` | `""` | Optional notify action name (for example `notify.mobile_app_phone`) |

## Behavior (v2)

- **Mode:** `queued` (`max: 10`, `max_exceeded: silent`).
- **Triggers:** `found` (BLE group or Node Status `off` -> `on`, after `open_debounce`), `reconnect` (`unavailable` -> `on`, after `open_debounce`), `lost` (BLE group `on` -> `off` after `loss_delay`, or Node Status `on` -> `off`/`unavailable`).
- **Actions:** On `lost` with `car_home` set, turn `car_home` on or off from the RSSI estimate. On `found`/`reconnect`, if the reconnect grace check, `min_off_time`, the trigger entity being `on`, the cover being `closed` and the time window all pass, call `cover.open_cover` and optionally notify.
- Migration from v1 and tuning guidance: `README_car_tag_v2.md`.

## Setup Order (v2)

1. Install `blueprints/automation/car_tag/v2/car_tag.yaml`.
2. Create an automation from `Car Tag (2.1.0)` and bind `esphome_ble` and `garage_door_cover`; add `wifi_backup_entity` (Node Status), `ha_uptime_sensor`, `car_home` and `garage_rssi` as needed.
3. Keep a separate automation that closes the door; v2 has no close timer.

# Legacy v1 (1.7.0)

Scope (v1) follows. Kept for existing automations; new setups should use v2.

## Scope (v1)

Automates garage door opening and auto-close timer start from an ignition-powered BLE iBeacon tag sensor, with an optional Wi-Fi backup trigger when an ESPHome BLE node reconnects after missing the BLE rising edge.

- **Does:** Open `garage_door_cover` when `esphome_ble` transitions `off` → `on` (with `open_debounce`), start `garage_door_timer_helper` when `esphome_ble` transitions `on` → `off` (with `close_debounce`), optionally recover missed opens when `wifi_backup_entity` transitions to `"on"`, respect the `open_after`/`open_before` time window, and send optional notifications to `notify_target`.
- **Does not:** Close the garage door directly when the timer expires (use a companion timer-finished automation), or require `wifi_backup_entity` for tags running on BLE alone.

## Min HA Version (v1)

Not declared in the YAML.

## Inputs (v1)

| Input | Type | Default | Purpose |
|---|---|---|---|
| `esphome_ble` | `entity` (`binary_sensor`, multiple) | required | BLE iBeacon group binary sensor(s) |
| `garage_door_cover` | `entity` (`cover`) | required | Garage door cover entity to open |
| `garage_door_status_entity` | `entity` (`binary_sensor`) | required | Binary door state (`on` = open, `off` = closed) |
| `garage_door_timer_helper` | `entity` (`timer`) | required | Timer helper started on departure/parked BLE loss |
| `person_entity` | `entity` (`person`) | `""` | Optional person entity for Wi-Fi backup arriving check and close-timer gate |
| `wifi_backup_entity` | `entity` (`binary_sensor`) | `[]` | Optional connectivity sensor of the car tag node itself (the powered ESPHome device in the car, not the garage BLE scanner; `to: "on"`); leave empty to disable the Wi-Fi backup |
| `open_debounce` | `duration` | `00:00:05` | Hold time on BLE `off` → `on` before opening |
| `close_debounce` | `duration` | `00:00:30` | Hold time on BLE `on` → `off` before starting close timer |
| `open_after` | `time` | `"00:00:00"` | Earliest time auto-open runs (`00:00:00` for both disables window) |
| `open_before` | `time` | `"00:00:00"` | Latest time auto-open runs (`00:00:00` for both disables window) |
| `notify_target` | `text` | `""` | Optional notify action name (e.g. `notify.mobile_app_phone`) |

## Behavior (v1)

- **Mode:** `single` (`max_exceeded: silent`).
- **Triggers:**
  - `ESPHome BLE Found`: `state` trigger on `esphome_ble`, `from: "off"` → `to: "on"`, `for: !input open_debounce`.
  - `ESPHome BLE Not Found`: `state` trigger on `esphome_ble`, `from: "on"` → `to: "off"`, `for: !input close_debounce`.
  - `WiFi Backup Online`: `state` trigger on `wifi_backup_entity`, `to: "on"`. When `wifi_backup_entity` is empty (`[]`), the trigger attaches a no-op listener and never fires.
- **Actions (`choose`):**
  1. **Branch 1 (`ESPHome BLE Found`):** Opens `garage_door_cover` when the cover is not `unavailable`, `garage_door_status_entity` is `'off'`, and the current time is within `open_after`–`open_before` (or both are `00:00:00`).
  2. **Branch 2 (`ESPHome BLE Not Found`):** Starts `garage_door_timer_helper` when `garage_door_cover` is not `unavailable`, `garage_door_status_entity` is `'on'`, and `person_entity` is empty or `'home'`.
  3. **Branch 3 (`WiFi Backup Online`):** Opens `garage_door_cover` when the cover is not `unavailable`, `garage_door_status_entity` is `'off'`, either any `esphome_ble` entity is `'on'` or (`person_entity` is set and `'not_home'`), and the open time window passes.

## Setup Order (v1)

1. Create a template `binary_sensor` for `garage_door_status_entity` (`on` = open, `off` = closed) and a `timer` helper for `garage_door_timer_helper`.
2. Install `blueprints/automation/car_tag/v1/car_tag.yaml`.
3. Create an automation from `Car Tag (1.7.0)` and configure the required entities (`esphome_ble`, `garage_door_cover`, `garage_door_status_entity`, `garage_door_timer_helper`) and optional `wifi_backup_entity` (leave empty to disable the Wi-Fi backup), `person_entity`, and `notify_target`.
4. Ensure a companion automation closes the garage door when `garage_door_timer_helper` finishes.
