# blueprints/automation/

Active automation blueprints. Each folder holds one blueprint family with its version folders. The current
versions, minimum Home Assistant versions and per-blueprint doc pages are in the
[docs index](../../docs/blueprints/README.md).

## WITB+ occupancy family

1. [`witb_plus/`](witb_plus/README.md) — WITB+ Occupancy (v4)
   - Room occupancy inference from doors + motion + optional mmWave.

2. [`witb_plus_actions_lights_fan/`](witb_plus_actions_lights_fan/README.md) — WITB+ Actions - Lights + Fan (v3)
   - Occupancy-driven light/fan control with safety tags, timer-driven run-on/soft-off flows, and external gating hooks.
   - Also holds the tag cleanup blueprint and the deprecated lights-only variant.

3. [`witb_transit_room/`](witb_transit_room/README.md) — WITB Transit Room (v2; v1 legacy)
   - WITB+ minus doors, for hallways and stairs. v1 is the older PIR-only hold-timer driver.

4. [`witb_plus_bed_sensor/`](witb_plus_bed_sensor/README.md) — WITB+ Bed → Force Occupied (v1)
   - Bedroom sleep guard; drives `force_occupied` to prevent WITB+ from clearing occupancy while someone is in bed.

5. [`humidity_controled_fan/`](humidity_controled_fan/README.md) — Bathroom Fan From Humidity Delta (v1)
   - Humidity-delta-based fan control with hysteresis and runtime safety limits.

6. [`flair/`](flair/README.md) — Smart Vents - Flair (v1)
   - Flair smart vent Active/Inactive control from `occupied_effective`.

7. [`light_brightness_window/`](light_brightness_window/README.md) — Light Brightness Window (v1)
   - Daily brightness window with snapshot/restore, optionally synced with the WITB+ Actions helpers.

## Lighting and sensors

- [`smart_night_light/`](smart_night_light/README.md) — Smart Night Light (v1)
- [`lights_at_sunset/`](lights_at_sunset/README.md) — Lights Based on Sun (Offset Restore) (v1)
- [`light_flash_alert/`](light_flash_alert/README.md) — Light Flash Alert (v1)
- [`door_open_light/`](door_open_light/README.md) — Door Open Light (v1)
- [`halo_display_sync/`](halo_display_sync/README.md) — Halo Display Sync (v1)
- [`holiday_lights/`](holiday_lights/README.md) — Holiday Lights (v1)
- [`lux_sensor/`](lux_sensor/README.md) — LUX Sensor Stable (v1)
- [`lux_sensor_sync/`](lux_sensor_sync/README.md) — Light Inferred From Lux Delta (v1)
- [`curtains_and_blinds/`](curtains_and_blinds/README.md) — Curtains & Blinds (v1)

## Switches, remotes and fans

- [`smart_dimmer/`](smart_dimmer/README.md) — Inovelli Smart Dimmer VZW31-SN button events (v1)
- [`zwave_scene_switch/`](zwave_scene_switch/README.md) — Z-Wave Scene Switch (v1)
- [`smart_bulb_mode_keeper/`](smart_bulb_mode_keeper/README.md) — Smart Bulb Mode Keeper (v1)
- [`zooz_zen37_remote/`](zooz_zen37_remote/README.md) — Zooz ZEN37 Wall Remote (v1)
- [`zooz_all_light_switch_modified/`](zooz_all_light_switch_modified/README.md) — Zooz ZEN71/72/76/77 button mapper (v1, deprecated)
- [`6_speed_fan/`](6_speed_fan/README.md) — 6 Speed Ceiling Fan Remote (v1)
- [`hair_ceiling_fan_remote_sync/`](hair_ceiling_fan_remote_sync/README.md) — HAIR Ceiling Fan Remote Sync (v1)
- [`air_purifier/`](air_purifier/README.md) — Air Purifier Group Reconciler (v1)
- [`co2_ventilation/`](co2_ventilation/README.md) — CO2 Ventilation (v1)

## Climate

- [`hvac_smart_vent_by_room_temp/`](hvac_smart_vent_by_room_temp/README.md) — HVAC Smart Vent by Room Temperature (not versioned in a `v<N>` folder)

## Garage, locks and security

- [`ratgdo/`](ratgdo/README.md) — Ratgdo 2.5i (v2)
- [`car_tag/`](car_tag/README.md) — Car Tag (v2; v1 legacy)
- [`real_automatic_garage_door_opener/`](real_automatic_garage_door_opener/v1/README_real_automatic_garage_door_opener_v1.md) — Proximity Garage Opener and Proximity Test (v1; no family README)
- [`lock_management_new/`](lock_management_new/README.md) — Auto Lock Door When Closed (v1)
- [`camera_person_alert/`](camera_person_alert/v1/README_camera_person_alert_v1.md) — Camera Person Alert (v1; no family README)

## Notifications, devices and chores

- [`state_announcement/`](state_announcement/README.md) — State Announcement (v1)
- [`device_offline_alert/`](device_offline_alert/README.md) — Device Offline Alert (v1)
- [`ups_alerts/`](ups_alerts/README.md) — UPS Alerts (NUT) (v1)
- [`vacuum_job_manager/`](vacuum_job_manager/README.md) — Vacuum Job Manager - iRobot (v1)
