# Examples

Copy-ready examples for the active blueprints in this repository.

## Contents

Every example targets the current blueprint except the ones marked legacy; their folder README says which.

### WITB family

- `witb_plus/`
  - Occupancy rooms config (WITB+ v4 helper package) and automation examples.
- `witb_plus_actions_lights_fan/`
  - Actions (v3) rooms config and automation examples, paired with the WITB+ v4 examples.
- `witb_transit_room/`
  - Stairs (Transit Room v2) automation and generated packages. `hallway_automation.yaml` is the legacy v1 driver.
- `witb_plus_bed_sensor/`
  - Bed sensor automation example (WITB+ Bed → Force Occupied v1; reuses existing WITB+ v4 helpers).
- `witb_lights/`
  - Script-hook instance examples and WITB actions binding snippet for VZW31-SN profiles.
- `humidity_controlled/`
  - Humidity baseline/delta package and fan automation example (Bathroom Fan From Humidity Delta v1 blueprint).
- `flair/`
  - Flair smart vent activity automation example (Flair v1 blueprint).
- `light_brightness_window/`
  - Standalone and WITB-room examples (Light Brightness Window v1 blueprint).
- `vacuum_job_manager/`
  - Vacuum helper package config and automation example.

### Lighting, sensors and fans

- `smart_night_light/`
  - Hallway night light example (Smart Night Light v1 blueprint).
- `lights_at_sunset/`
  - Exterior lights example (Lights Based on Sun v1 blueprint).
- `light_flash_alert/`
  - Entry doors flash alert example (Light Flash Alert v1 blueprint).
- `holiday_lights/`
  - Exterior holiday lights example (Holiday Lights v1 blueprint).
- `lux_sensor/`
  - Lux threshold helper example (LUX Sensor Stable v1 blueprint).
- `lux_sensor_sync/`
  - Lux baseline/delta package and light-inference automation example (Light Inferred From Lux Delta v1 blueprint).
- `curtains_and_blinds/`
  - Living room curtains example (Curtains & Blinds v1 blueprint).
- `6_speed_fan/`
  - Living room fan remote example (6 Speed Ceiling Fan Remote v1 blueprint).
- `hair_ceiling_fan_send/`
  - HAIR ceiling fan and fan-light RF sender script example (HAIR Ceiling Fan Send v1 blueprint).
- `hair_ceiling_fan_remote_sync/`
  - HAIR handheld remote state-sync automation example (HAIR Ceiling Fan Remote Sync v1 blueprint).
- `co2_ventilation/`
  - Bedroom CO2 ventilation automation and `input_text` run-state helper example (CO2 Ventilation v1 blueprint).
- `group_set_state/`
  - Group light/fan on/off script examples with optional opposite-state filtering (Set group state v1 blueprint).
- `group_toggle/`
  - Synchronized light-group toggle script examples with optional brightness and color temperature (Group toggle v1 blueprint).

### Switches and remotes

- `smart_dimmer/`
  - Inovelli VZW31-SN button mapping example (Smart Dimmer v1 blueprint).
- `zwave_scene_switch/`
  - Z-Wave scene switch button mapping example (Z-Wave Scene Switch v1 blueprint).
- `zooz/`
  - Zooz switch button-mapping example for the deprecated Zooz All Light Switch (Modified) blueprint; use `zwave_scene_switch/` for new setups.
- `zooz_zen37_remote/`
  - Zooz ZEN37 wall remote example (Zooz ZEN37 Wall Remote v1 blueprint).
- `smart_bulb_mode_keeper/`
  - Keep a Z-Wave switch in smart bulb mode and restore its bulbs (Smart Bulb Mode Keeper v1 blueprint).

### Garage, locks and notifications

- `ratgdo/`
  - Ratgdo 2.5i garage door automation example (`ratgdo_25i.yaml`, v2.2.2).
- `car_tag/`
  - BLE-based garage door automation example (Car Tag v2).
- `lock_management_new/`
  - Side door auto-lock example (Auto Lock Door When Closed v1 blueprint).
- `state_announcement/`
  - Lock and garage door announcement examples (State Announcement v1 blueprint).
- `device_offline_alert/`
  - Water and energy monitor examples (Device Offline Alert v1 blueprint).
- `ups_alerts/`
  - UPS automation instance and NUT status template sensors (UPS Alerts v1 blueprint).
- `door_open_light/`
  - Door Open Light automation instance (Door Open Light v1 blueprint).
- `halo_display_sync/`
  - Halo Display Sync automation instance (Halo Display Sync v1 blueprint).
- `away_arm_check/`
  - Leave and arm script example with pre-arm scripts, lock/cover verification, and failure alerts (Leave and arm with checks v1 blueprint).
- `scheduled_device_restart/`
  - Scheduled device restart automation example (Scheduled Device Restart v1 blueprint).

Blueprints with no example folder: Air Purifier, Camera Person Alert, HVAC Smart Vent by Room Temperature,
Proximity Garage Opener and Proximity Test, and the WITB+ Actions Tag Cleanup and deprecated Lights-only variants.

## Notes

- Package YAML files are meant for `homeassistant.packages`.
- Automation YAML files are meant for `automations.yaml` (or UI YAML mode).
- Replace entity IDs and blueprint `path` values with your own. `YOUR_NAMESPACE/<file>.yaml` is a placeholder: replace the WHOLE `path` with the installed blueprint path, not only the namespace. HA's GitHub importer saves a blueprint as `<owner>/<filename>.yaml` (e.g. `asucrews/<filename>.yaml`), with no version folders. Where two versions share a filename (Car Tag v1/v2, WITB Transit Room v1/v2) use the path of the one you imported.
