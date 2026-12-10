# Examples

Copy-ready examples for the active blueprints in this repository.

## Contents

Examples that are legacy or incomplete against the current blueprint are marked; their folder README says what is stale.

### WITB family

- `witb_plus/`
  - Occupancy package and automation examples. Incomplete: the automations use the old `witb_plus/v3` path and omit the required `exit_eval_timer` input of WITB+ v4.
- `witb_plus_actions_lights_fan/`
  - Actions package and automation examples. The `v3_*` automations and `rooms_witb_actions_v3.example.yaml` target v3 but pass two inputs v3 does not have (`fan_skip_on_if_already_on`, `skip_on_if_any_light_on`); the files without the `v3_` prefix are legacy v2 and use inputs that no longer exist.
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
  - Vacuum helper package and automation example. Incomplete: the automation omits the required `canceled_counter` input.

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

### Switches and remotes

- `smart_dimmer/`
  - Inovelli VZW31-SN button mapping example (Smart Dimmer v1 blueprint).
- `zwave_scene_switch/`
  - Z-Wave scene switch button mapping example (Z-Wave Scene Switch v1 blueprint).
- `zooz/`
  - Zooz switch button-mapping example for the deprecated Zooz All Light Switch (Modified) blueprint; use `zwave_scene_switch/` for new setups.
- `zooz_zen37_remote/`
  - Zooz ZEN37 wall remote example (Zooz ZEN37 Wall Remote v1 blueprint).

### Garage, locks and notifications

- `ratgdo/`
  - Ratgdo 2.5i garage door automation example. Legacy: it points at `ratgdo_2.5i.yaml` (v2.1.2); the current blueprint is `ratgdo_25i.yaml`.
- `car_tag/`
  - BLE-based garage door automation example. Legacy: written for Car Tag v1; the current blueprint is v2.
- `lock_management_new/`
  - Side door auto-lock example (Auto Lock Door When Closed v1 blueprint).
- `state_announcement/`
  - Lock and garage door announcement examples (State Announcement v1 blueprint).
- `device_offline_alert/`
  - Water and energy monitor examples (Device Offline Alert v1 blueprint).

Blueprints with no example folder: Air Purifier, Camera Person Alert, HVAC Smart Vent by Room Temperature,
Proximity Garage Opener and Proximity Test, and the WITB+ Actions Tag Cleanup and deprecated Lights-only variants.

## Notes

- Package YAML files are meant for `homeassistant.packages`.
- Automation YAML files are meant for `automations.yaml` (or UI YAML mode).
- Replace entity IDs and blueprint `path` values with your own (`YOUR_NAMESPACE/...` is a placeholder).
