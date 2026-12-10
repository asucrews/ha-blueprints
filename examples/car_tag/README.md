# Car Tag - Garage Door Examples

Blueprint source:
- `blueprints/automation/car_tag/v2/car_tag.yaml` (2.1.0)

The v1 blueprint (`blueprints/automation/car_tag/v1/car_tag.yaml`) is legacy and has no example here.

## Files

- `car_tag_automation.yaml`

## How To Use

1. Copy `car_tag_automation.yaml` and update:
   - `use_blueprint.path` with the whole installed blueprint path (replace the whole `path`, not just the namespace; see the note in `car_tag_automation.yaml`)
   - `esphome_ble` — your BLE presence group for the car (required)
   - `garage_door_cover` — your garage cover entity (required)
   - `wifi_backup_entity` — the status sensor of the car tag node itself, the powered ESPHome device in the car (e.g. `binary_sensor.car_tag_status`). Not the garage BLE scanner's status: this input is a primary open trigger, so a scanner reconnect or reboot would open the door with the car away. Optional
   - `ha_uptime_sensor`, `car_home`, `garage_rssi` — optional; remove the ones you do not use
   - `notify_target` — your notification action (optional)
2. Paste the result into your `automations.yaml` or HA YAML editor.
3. v2 has no close timer. Use a separate garage auto-close automation if you want the door closed again.
