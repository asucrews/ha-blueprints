# Car Tag Automation Blueprint (v1, legacy)

**Blueprint:** `car_tag.yaml` (version 1.7.0, `blueprints/automation/car_tag/v1/car_tag.yaml`). Min HA version: not declared. Superseded by [v2](../v2/README_car_tag_v2.md); kept for existing automations.

A Home Assistant blueprint that automates garage door control using a BLE car tag sensor, with an optional WiFi backup trigger for resilience when an ESPHome node is temporarily offline.

## How It Works

The automation listens for state changes on a BLE iBeacon group sensor attached to the car. Since the tag is only `on` when the car is on, the rising and falling edges of that signal carry clear intent:

- `off → on` (car turned on) → open the garage door
- `on → off` (car turned off) → start the close timer

A WiFi backup trigger (optional) fires when the car tag's own ESPHome node (the powered device in the car, not the garage BLE scanner) comes back online after being down, catching cases where the BLE rising edge was missed. Leave `wifi_backup_entity` empty to disable the Wi-Fi backup and run on BLE alone.

## Requirements

- ESPHome node with BLE scanning (ESP32 or ESP32-S3 recommended)
- BLE iBeacon tag in the car powered by the car's ignition
- Ratgdo or compatible garage door cover entity
- Binary sensor for clean door state (e.g. `binary_sensor.garage_main_door_status`, template: `{{ not is_state('cover.garage_ratgdo_...', 'closed') }}`)
- HA timer helper for the close delay
- Person entity (optional, used for WiFi backup arriving case)

## Inputs

| Input | Description | Default |
|---|---|---|
| `esphome_ble` | BLE iBeacon group binary sensor(s) | required |
| `garage_door_cover` | Garage door cover entity | required |
| `garage_door_status_entity` | Binary sensor for clean door state: `on` = open, `off` = closed | required |
| `garage_door_timer_helper` | Timer helper for auto-close delay | required |
| `wifi_backup_entity` | ESPHome node connectivity sensor (optional; leave empty to disable the Wi-Fi backup) | `[]` (disabled) |
| `person_entity` | Person entity for arriving confirmation | optional |
| `open_debounce` | How long BLE must be detected before opening | 5 seconds |
| `close_debounce` | How long BLE must be absent before starting close timer | 30 seconds |
| `open_after` | Earliest time door will auto-open | 00:00:00 (disabled) |
| `open_before` | Latest time door will auto-open | 00:00:00 (disabled) |
| `notify_target` | Notification service (e.g. notify.mobile_app_phone) | optional |

## Use Cases

See [use_cases_car_tag.md](use_cases_car_tag.md) for the full list of supported scenarios.

## Rules

See [rules_car_tag.md](rules_car_tag.md) for the full rule set governing this automation.

## Race Condition Handling

When BLE and WiFi backup signals arrive close together, double-action is prevented naturally by the door state gate — if either path already opened the door, the other sees it is no longer `closed` and does nothing.

## Version History

See [CHANGELOG_car_tag.md](CHANGELOG_car_tag.md) for full version history and release notes.

## Notes

- The `wifi_backup_entity` is optional (leave empty to disable the Wi-Fi backup). When configured, it should be the connectivity sensor of the car tag node itself (`binary_sensor.{tag_node}_status`, the powered ESPHome device in the car), **not** the garage BLE scanner's status and **not** a phone or router tracker; a scanner reconnect would otherwise open the door. It is specifically for catching missed BLE edges when the node was temporarily offline.
- The `garage_door_status_entity` should be a template binary sensor derived from the cover entity (`on` = open, `off` = closed). This avoids ambiguity in the cover's multi-value state (`open`, `opening`, `closing`, `closed`).
- The physical wall button on the Ratgdo cancels the auto-close timer for the current session.
- Time window (`open_after` / `open_before`) applies to both BLE and WiFi backup open paths. Set both to `00:00:00` to disable.

## File Structure

```
car_tag.yaml        # Blueprint
rules_car_tag.md          # Automation rules
use_cases_car_tag.md      # Supported use cases
README_car_tag_v1.md   # This file
CHANGELOG_car_tag.md   # Version history
```
