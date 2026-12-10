# Car Tag - Garage Door Examples

Blueprint source:
- `blueprints/automation/car_tag/v2/car_tag.yaml` (2.1.0)

The v1 blueprint (`blueprints/automation/car_tag/v1/car_tag.yaml`) is legacy and has no example here.

## Files

- `car_tag_automation.yaml`

## How To Use

1. Copy `car_tag_automation.yaml` and update:
   - `use_blueprint.path` with your namespace
   - `esphome_ble` — your BLE presence group for the car (required)
   - `garage_door_cover` — your garage cover entity (required)
   - `wifi_backup_entity` — your ESPHome node status sensor (optional, but it is a primary open trigger)
   - `ha_uptime_sensor`, `car_home`, `garage_rssi` — optional; remove the ones you do not use
   - `notify_target` — your notification action (optional)
2. Paste the result into your `automations.yaml` or HA YAML editor.
3. v2 has no close timer. Use a separate garage auto-close automation if you want the door closed again.
