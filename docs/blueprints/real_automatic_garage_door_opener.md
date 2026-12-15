# Proximity Garage Opener & Proximity Test

Implementation documentation for both blueprints in `real_automatic_garage_door_opener/v1`:
- **`proximity_garage_opener.yaml`** (`v1.0.2`) — automated garage door opener on proximity approach.
- **`proximity_test.yaml`** (`v1.0.3`) — notification-only test blueprint for validating proximity triggers.

## Scope

- **`proximity_garage_opener.yaml`:** Opens a garage door when a tracked person approaches within `distance_threshold` while not already home, confirmed by a Car Tag iBeacon `binary_sensor`, a closed garage door sensor, and an `input_boolean` arrival latch + cooldown delay.
- **`proximity_test.yaml`:** Sends Companion app notifications on `approaching` and `departing` threshold crossings without controlling any garage door or requiring a Car Tag sensor.
- **Distance entities:** `proximity_test.yaml` requires a `sensor` domain distance entity (reading its state; legacy `proximity`-domain entities no longer exist in Home Assistant). `proximity_garage_opener.yaml` still accepts either `proximity` domain entities (reading the `distance` attribute) or `sensor` domain distance entities (reading state).

## Source

- Opener blueprint: `blueprints/automation/real_automatic_garage_door_opener/v1/proximity_garage_opener.yaml`
- Test blueprint: `blueprints/automation/real_automatic_garage_door_opener/v1/proximity_test.yaml`
- Companion helpers: `blueprints/automation/real_automatic_garage_door_opener/v1/proximity_garage_opener_helpers.yaml`
- Blueprint README: `blueprints/automation/real_automatic_garage_door_opener/v1/README_real_automatic_garage_door_opener_v1.md`
- Changelogs: `CHANGELOG_proximity_garage_opener.md`, `CHANGELOG_proximity_test.md`

## Min HA Version

`2026.12.1` (both files)

## Inputs

### `proximity_garage_opener.yaml`

| Section | Input | Type | Default | Purpose |
|---|---|---|---|---|
| `tracking` | `proximity_entity` | `entity` (`proximity` / `sensor`) | required | Proximity or distance sensor (e.g. `sensor.example_proximity_distance`) |
| `tracking` | `tracked_person` | `entity` (`person` / `device_tracker`) | required | Tracked person/device; must not be `home`/`unknown`/`unavailable` |
| `threshold` | `distance_threshold` | `number` (`10–1000`, m) | `62` | Approach distance threshold in meters |
| `car_tag` | `car_tag_entity` | `entity` (`binary_sensor`) | required | Car Tag iBeacon sensor confirming user is in the vehicle |
| `garage` | `garage_door_entity` | `entity` (`cover`) | required | Garage door cover entity to open |
| `garage` | `garage_door_status_entity` | `entity` (`binary_sensor`) | required | Door status (`on` = open, `off` = closed) |
| `arrival_guard` | `arrival_latch_entity` | `entity` (`input_boolean`) | required | One-shot latch preventing re-triggers |
| `arrival_guard` | `cooldown_minutes` | `number` (`1–60`, min) | `10` | Cooldown delay before resetting the arrival latch |
| `notification` | `notify_device` | `device` (`mobile_app`) | required | Companion app device to notify |
| `notification` | `notify_service` | `text` | `""` | Optional notify service override (e.g. `notify.mobile_app_example_phone`) |
| `notification` | `notification_title` | `text` | `"Garage Opening"` | Notification title |
| `notification` | `notification_message` | `text` | `"Welcome home — opening the garage."` | Notification body |

### `proximity_test.yaml`

| Section | Input | Type | Default | Purpose |
|---|---|---|---|---|
| `tracking` | `proximity_entity` | `entity` (`sensor`) | required | Distance sensor |
| `tracking` | `tracked_person` | `entity` (`person` / `device_tracker`) | required | Tracked person/device |
| `threshold` | `distance_threshold` | `number` (`10–2000`, m) | `500` | Threshold in meters for approach/departure alerts |
| `notification` | `notify_device` | `device` (`mobile_app`) | required | Companion app device to notify |
| `notification` | `notify_service` | `text` | `""` | Optional notify service override |
| `notification` | `approaching_title` | `text` | `"[TEST] Approaching"` | Title for approach alert |
| `notification` | `departing_title` | `text` | `"[TEST] Departing"` | Title for departure alert |

## Behavior

- **`proximity_garage_opener.yaml` (`mode: single`):** Triggers (`template`) when `0 <= current_distance <= distance_threshold`. Conditions require `tracked_person` not `home`/`unknown`/`unavailable`, `car_tag_entity` `on`, `arrival_latch_entity` `off`, and `garage_door_status_entity` `off`. Actions turn on `arrival_latch_entity`, notify the resolved device/service, call `cover.open_cover`, wait `cooldown_minutes`, and turn off `arrival_latch_entity`.
- **`proximity_test.yaml` (`mode: single`):** Two template triggers (`approaching` when `0 <= d <= distance_threshold`, `departing` when `d > distance_threshold`). Approaching requires `tracked_person` not `home`/`unknown`/`unavailable`; departing requires `tracked_person` in `['home', 'not_home']`. Sends a diagnostic notification with distance and person state.

## Setup Order

1. Start by installing `proximity_test.yaml` with a larger threshold (e.g. `500` m) to confirm approach/departure triggers fire reliably.
2. Deploy `proximity_garage_opener_helpers.yaml` to create one `input_boolean` arrival latch per tracked person.
3. Install `proximity_garage_opener.yaml`, create an automation from `Proximity Garage Opener (1.0.2)`, and bind the proximity entity, tracked person, Car Tag sensor, garage cover/status entities, arrival latch, and notification target.
4. Remove or disable the `proximity_test.yaml` automation once validated.
