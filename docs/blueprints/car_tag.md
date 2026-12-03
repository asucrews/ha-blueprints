# Car Tag

Implementation documentation for `car_tag.yaml` (`v1.7.0`).

## Source

- Blueprint: `blueprints/automation/car_tag/v1/car_tag.yaml`
- Blueprint README: `blueprints/automation/car_tag/v1/README_car_tag_v1.md`
- Changelog: `blueprints/automation/car_tag/v1/CHANGELOG_car_tag.md`
- Rules: `blueprints/automation/car_tag/v1/rules_car_tag.md`
- Use cases: `blueprints/automation/car_tag/v1/use_cases_car_tag.md`
- Example: `examples/car_tag/car_tag_automation.yaml`

## Scope

Automates garage door opening and auto-close timer start from an ignition-powered BLE iBeacon tag sensor, with an optional Wi-Fi backup trigger when an ESPHome BLE node reconnects after missing the BLE rising edge.

- **Does:** Open `garage_door_cover` when `esphome_ble` transitions `off` → `on` (with `open_debounce`), start `garage_door_timer_helper` when `esphome_ble` transitions `on` → `off` (with `close_debounce`), optionally recover missed opens when `wifi_backup_entity` transitions to `"on"`, respect the `open_after`/`open_before` time window, and send optional notifications to `notify_target`.
- **Does not:** Close the garage door directly when the timer expires (use a companion timer-finished automation), or require `wifi_backup_entity` for tags running on BLE alone.

## Min HA Version

`2024.10.0` (uses `triggers:`/`actions:` automation syntax and `action:` sequence steps).

## Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `esphome_ble` | `entity` (`binary_sensor`, multiple) | required | BLE iBeacon group binary sensor(s) |
| `garage_door_cover` | `entity` (`cover`) | required | Garage door cover entity to open |
| `garage_door_status_entity` | `entity` (`binary_sensor`) | required | Binary door state (`on` = open, `off` = closed) |
| `garage_door_timer_helper` | `entity` (`timer`) | required | Timer helper started on departure/parked BLE loss |
| `person_entity` | `entity` (`person`) | `""` | Optional person entity for Wi-Fi backup arriving check and close-timer gate |
| `wifi_backup_entity` | `entity` (`binary_sensor`) | `[]` | Optional ESPHome node connectivity sensor (`to: "on"`); leave empty to disable the Wi-Fi backup |
| `open_debounce` | `duration` | `00:00:05` | Hold time on BLE `off` → `on` before opening |
| `close_debounce` | `duration` | `00:00:30` | Hold time on BLE `on` → `off` before starting close timer |
| `open_after` | `time` | `"00:00:00"` | Earliest time auto-open runs (`00:00:00` for both disables window) |
| `open_before` | `time` | `"00:00:00"` | Latest time auto-open runs (`00:00:00` for both disables window) |
| `notify_target` | `text` | `""` | Optional notify action name (e.g. `notify.mobile_app_phone`) |

## Behavior

- **Mode:** `single` (`max_exceeded: silent`).
- **Triggers:**
  - `ESPHome BLE Found`: `state` trigger on `esphome_ble`, `from: "off"` → `to: "on"`, `for: !input open_debounce`.
  - `ESPHome BLE Not Found`: `state` trigger on `esphome_ble`, `from: "on"` → `to: "off"`, `for: !input close_debounce`.
  - `WiFi Backup Online`: `state` trigger on `wifi_backup_entity`, `to: "on"`. When `wifi_backup_entity` is empty (`[]`), the trigger attaches a no-op listener and never fires.
- **Actions (`choose`):**
  1. **Branch 1 (`ESPHome BLE Found`):** Opens `garage_door_cover` when the cover is not `unavailable`, `garage_door_status_entity` is `'off'`, and the current time is within `open_after`–`open_before` (or both are `00:00:00`).
  2. **Branch 2 (`ESPHome BLE Not Found`):** Starts `garage_door_timer_helper` when `garage_door_cover` is not `unavailable`, `garage_door_status_entity` is `'on'`, and `person_entity` is empty or `'home'`.
  3. **Branch 3 (`WiFi Backup Online`):** Opens `garage_door_cover` when the cover is not `unavailable`, `garage_door_status_entity` is `'off'`, either any `esphome_ble` entity is `'on'` or (`person_entity` is set and `'not_home'`), and the open time window passes.

## Setup Order

1. Create a template `binary_sensor` for `garage_door_status_entity` (`on` = open, `off` = closed) and a `timer` helper for `garage_door_timer_helper`.
2. Install `blueprints/automation/car_tag/v1/car_tag.yaml`.
3. Create an automation from `Car Tag (1.7.0)` and configure the required entities (`esphome_ble`, `garage_door_cover`, `garage_door_status_entity`, `garage_door_timer_helper`) and optional `wifi_backup_entity` (leave empty to disable the Wi-Fi backup), `person_entity`, and `notify_target`.
4. Ensure a companion automation closes the garage door when `garage_door_timer_helper` finishes.
