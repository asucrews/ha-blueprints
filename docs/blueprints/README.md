# Blueprint Docs

This folder contains implementation-focused documentation for the active blueprints in this repository.

## Compatibility Matrix

| Blueprint | Type | Version | Min HA | Docs |
| --- | --- | --- | --- | --- |
| `witb_plus.yaml` | automation | `v4.6.4` | `2026.12.1` | `witb_plus.md` |
| `witb_plus_actions_lights_fan.yaml` | automation | `v3.8.1` | `2026.12.1` | [`README_witb_plus_actions_lights_fan_v3.md`](../../blueprints/automation/witb_plus_actions_lights_fan/v3/README_witb_plus_actions_lights_fan_v3.md) (short page: [`witb_plus_actions_lights_fan.md`](./witb_plus_actions_lights_fan.md)) |
| `humidity_controled_fan.yaml` | automation | `v1.2.0` | `2026.12.1` | `bathroom_fan_from_humidity_delta.md` |
| `vacuum_job_manager.yaml` | automation | `v1.3.1` | `2026.12.1` | `vacuum_job_manager.md` |
| `witb_transit_room.yaml` | automation | `v2.0.4` | `2026.12.1` | `witb_transit_room.md` |
| [witb_transit_room v1](../../blueprints/automation/witb_transit_room/v1/witb_transit_room.yaml) (legacy) | automation | `v1.0.2` | `2026.12.1` | `witb_transit_room.md` |
| `witb_plus_bed_force_occupied.yaml` | automation | `v1.0.2` | `2026.12.1` | `witb_plus_bed_force_occupied.md` |
| `smart_night_light.yaml` | automation | `v1.10.0` | `2026.12.1` | `smart_night_light.md` |
| `light_flash_alert.yaml` | automation | `v1.2.2` | `2026.12.1` | `light_flash_alert.md` |
| `device_offline_alert.yaml` | automation | `v1.0.2` | `2026.12.1` | `device_offline_alert.md` |
| `state_announcement.yaml` | automation | `v1.2.1` | `2026.12.1` | `state_announcement.md` |
| `smart_dimmer.yaml` | automation | `v1.1.1` | `2026.12.1` | `smart_dimmer.md` |
| `lock_management_new.yaml` | automation | `v0.1.1` | `2026.12.1` | `lock_management_new.md` |
| `6_speed_fan.yaml` | automation | `v1.2.1` | `2026.12.1` | `6_speed_fan.md` |
| `lights_at_sunset.yaml` | automation | `v1.2.1` | `2026.12.1` | `lights_at_sunset.md` |
| `lux_sensor.yaml` | automation | `v1.2.1` | `2026.12.1` | `lux_sensor.md` |
| `car_tag.yaml` | automation | `v2.1.1` | `2026.12.1` | `car_tag.md` |
| [car_tag v1](../../blueprints/automation/car_tag/v1/car_tag.yaml) (legacy) | automation | `v1.7.1` | `2026.12.1` | `car_tag.md` |
| `light_brightness_window.yaml` | automation | `v1.2.0` | `2026.12.1` | `light_brightness_window.md` |
| `zwave_scene_switch.yaml` | automation | `v1.1.1` | `2026.12.1` | `zwave_scene_switch.md` |
| `curtains_and_blinds.yaml` | automation | `v1.0.1` | `2026.12.1` | `curtains_and_blinds.md` |
| `holiday_lights.yaml` | automation | `v1.1.1` | `2026.12.1` | `holiday_lights.md` |
| `zooz_zen37_remote.yaml` | automation | `v1.0.1` | `2026.12.1` | `zooz_zen37_remote.md` |
| `air_purifier.yaml` | automation | `v1.1.3` | `2026.12.1` | [`air_purifier.md`](./air_purifier.md) |
| `camera_person_alert.yaml` | automation | `v1.3.2` | `2026.12.1` | [`camera_person_alert.md`](./camera_person_alert.md) |
| `flair.yaml` | automation | `v1.1.2` | `2026.12.1` | [`flair.md`](./flair.md) |
| `hvac_smart_vent_by_room_temp.yaml` | automation | `v1.0.1` | `2026.12.1` | [`hvac_smart_vent_by_room_temp.md`](./hvac_smart_vent_by_room_temp.md) |
| `lux_sensor_sync.yaml` | automation | `v1.1.1` | `2026.12.1` | [`lux_sensor_sync.md`](./lux_sensor_sync.md) |
| `ratgdo_2.5i.yaml` | automation | `v2.1.3` | `2026.12.1` | [`ratgdo.md`](./ratgdo.md) |
| `ratgdo_25i.yaml` | automation | `v2.2.2` | `2026.12.1` | [`ratgdo.md`](./ratgdo.md) |
| `proximity_garage_opener.yaml` | automation | `v1.1.0` | `2026.12.1` | [`real_automatic_garage_door_opener.md`](./real_automatic_garage_door_opener.md) |
| `proximity_test.yaml` | automation | `v1.1.0` | `2026.12.1` | [`real_automatic_garage_door_opener.md`](./real_automatic_garage_door_opener.md) |
| `witb_plus_actions_lights.yaml` | automation | `v3.0.6` | `2026.12.1` | [`witb_plus_actions_lights.md`](./witb_plus_actions_lights.md) (deprecated — use `witb_plus_actions_lights_fan.yaml` with empty fan targets/helpers and `fan_turn_on_on_occupy` / `fan_turn_off_on_vacant` set to `false` to prevent fan-related startup Config Warnings; see migration guide) |
| `witb_plus_actions_cleanup.yaml` | automation | `v1.0.2` | `2026.12.1` | [`witb_plus_actions_cleanup.md`](./witb_plus_actions_cleanup.md) |
| `zooz-all.yaml` | automation | `v1.0.1` | `2026.12.1` | [`zooz_all_light_switch_modified.md`](./zooz_all_light_switch_modified.md) |
| `hair_ceiling_fan_remote_sync.yaml` | automation | `v1.2.0` | `2026.12.1` | [`hair_ceiling_fan_remote_sync.md`](./hair_ceiling_fan_remote_sync.md) |
| `ups_alerts.yaml` | automation | `v1.1.0` | `2026.12.1` | [`ups_alerts.md`](./ups_alerts.md) |
| `door_open_light.yaml` | automation | `v1.1.0` | `2026.12.1` | [`door_open_light.md`](./door_open_light.md) |
| `halo_display_sync.yaml` | automation | `v1.0.0` | `2026.12.1` | [`halo_display_sync.md`](./halo_display_sync.md) |
| `co2_ventilation.yaml` | automation | `v1.5.1` | `2026.12.1` | [`co2_ventilation.md`](./co2_ventilation.md) |
| `scheduled_device_restart.yaml` | automation | `v1.0.0` | `2026.12.1` | [`scheduled_device_restart.md`](./scheduled_device_restart.md) |
| `witb_lights_on_hook_vzw31sn.yaml` | script | `v2.5.0` | `2026.12.1` | `witb_lights_on_hook_vzw31_sn.md` |
| `witb_lights_off_hook_vzw31sn.yaml` | script | `v2.5.0` | `2026.12.1` | `witb_lights_off_hook_vzw31_sn.md` |
| `witb_lights_on_hook_zen71.yaml` | script | `v1.1.0` | `2026.12.1` | [`witb_lights_on_hook_zen71.md`](./witb_lights_on_hook_zen71.md) |
| `witb_lights_off_hook_zen71.yaml` | script | `v1.1.0` | `2026.12.1` | [`witb_lights_off_hook_zen71.md`](./witb_lights_off_hook_zen71.md) |
| `hair_ceiling_fan_send.yaml` | script | `v1.2.0` | `2026.12.1` | [`hair_ceiling_fan_send.md`](./hair_ceiling_fan_send.md) |
| `group_set_state.yaml` | script | `v1.0.0` | `2026.12.1` | [`group_set_state.md`](./group_set_state.md) |
| `group_toggle.yaml` | script | `v1.0.0` | `2026.12.1` | [`group_toggle.md`](./group_toggle.md) |
| `away_arm_check.yaml` | script | `v1.0.0` | `2026.12.1` | [`away_arm_check.md`](./away_arm_check.md) |
| `restart_hook_test.yaml` | script | `v1.1.0` | `2026.12.1` | [`restart_hook_test.md`](./restart_hook_test.md) |
| `restart_smart_bulb_mode.yaml` | script | `v1.0.3` | `2026.12.1` | [`restart_smart_bulb_mode.md`](./restart_smart_bulb_mode.md) |
| `smart_bulb_mode_keeper.yaml` | automation | `v1.0.0` | `2026.12.1` | [`smart_bulb_mode_keeper.md`](./smart_bulb_mode_keeper.md) |

## Automation Blueprints

1. [WITB+ Occupancy](./witb_plus.md)
   - Source: `blueprints/automation/witb_plus/v4/witb_plus.yaml`
   - Companion helpers template: `blueprints/automation/witb_plus/v4/witb_plus_package_template.yaml`
   - Generator: `blueprints/generate_witb_packages_templated.py`

2. [WITB+ Actions - Lights + Fan (v3)](../../blueprints/automation/witb_plus_actions_lights_fan/v3/README_witb_plus_actions_lights_fan_v3.md)
   - Source: `blueprints/automation/witb_plus_actions_lights_fan/v3/witb_plus_actions_lights_fan.yaml`
   - Companion helpers template: `blueprints/automation/witb_plus_actions_lights_fan/v3/witb_plus_actions_lights_fan_package_template.yaml`
   - Generator: `blueprints/generate_witb_packages_templated.py`
   - Short overview page: [witb_plus_actions_lights_fan.md](./witb_plus_actions_lights_fan.md)

3. [Bathroom Fan From Humidity Delta](./bathroom_fan_from_humidity_delta.md)
   - Source: `blueprints/automation/humidity_controled_fan/v1/humidity_controled_fan.yaml`
   - Companion helpers template: `blueprints/automation/humidity_controled_fan/v1/humidity_controled_fan_package_template.yaml`
   - Generator: `blueprints/generate_witb_packages_templated.py`

4. [Vacuum Job Manager](./vacuum_job_manager.md)
   - Source: `blueprints/automation/vacuum_job_manager/v1/vacuum_job_manager.yaml`
   - Companion helpers template: `blueprints/automation/vacuum_job_manager/v1/vacuum_job_manager_package_template.yaml`
   - Generator: `blueprints/generate_witb_packages_templated.py`

5. [WITB Transit Room](./witb_transit_room.md)
   - Source (current, v2): `blueprints/automation/witb_transit_room/v2/witb_transit_room.yaml`
   - Legacy v1: `blueprints/automation/witb_transit_room/v1/witb_transit_room.yaml`, helpers template `blueprints/automation/witb_transit_room/v1/witb_transit_room_package_template.yaml`
   - Companion helpers template (v2): `blueprints/automation/witb_transit_room/v2/witb_transit_room_package_template.yaml`
   - Generator config (v2): `blueprints/automation/witb_transit_room/v2/rooms.yaml`

6. [WITB+ Bed → Force Occupied](./witb_plus_bed_force_occupied.md)
   - Source: `blueprints/automation/witb_plus_bed_sensor/v1/witb_plus_bed_force_occupied.yaml`

7. [Smart Night Light](./smart_night_light.md)
   - Source: `blueprints/automation/smart_night_light/v1/smart_night_light.yaml`
   - Example: `examples/smart_night_light/hallway_automation.yaml`

8. [Light Flash Alert](./light_flash_alert.md)
   - Source: `blueprints/automation/light_flash_alert/v1/light_flash_alert.yaml`
   - Example: `examples/light_flash_alert/entry_doors_automation.yaml`

9. [Device Offline Alert](./device_offline_alert.md)
   - Source: `blueprints/automation/device_offline_alert/v1/device_offline_alert.yaml`
   - Examples: `examples/device_offline_alert/water_monitor_automation.yaml`, `examples/device_offline_alert/energy_monitor_automation.yaml`

10. [State Announcement](./state_announcement.md)
    - Source: `blueprints/automation/state_announcement/v1/state_announcement.yaml`
    - Examples: `examples/state_announcement/front_door_lock_automation.yaml`, `examples/state_announcement/garage_door_automation.yaml`

11. [Inovelli Smart Dimmer (VZW31-SN)](./smart_dimmer.md)
    - Source: `blueprints/automation/smart_dimmer/v1/smart_dimmer.yaml`
    - Example: `examples/smart_dimmer/living_room_automation.yaml`

12. [Auto Lock Door When Closed](./lock_management_new.md)
    - Source: `blueprints/automation/lock_management_new/v1/lock_management_new.yaml`
    - Example: `examples/lock_management_new/side_door_automation.yaml`

13. [6 Speed Ceiling Fan Remote](./6_speed_fan.md)
    - Source: `blueprints/automation/6_speed_fan/v1/6_speed_fan.yaml`
    - Example: `examples/6_speed_fan/living_room_automation.yaml`

14. [Lights Based on Sun (Offset Restore)](./lights_at_sunset.md)
    - Source: `blueprints/automation/lights_at_sunset/v1/lights_at_sunset.yaml`
    - Example: `examples/lights_at_sunset/exterior_lights_automation.yaml`

15. [LUX Sensor Stable](./lux_sensor.md)
    - Source: `blueprints/automation/lux_sensor/v1/lux_sensor.yaml`
    - Companion helpers template: `blueprints/automation/lux_sensor/v1/lux_sensor_package_template.yaml`
    - Example: `examples/lux_sensor/living_room_automation.yaml`

16. [Car Tag](./car_tag.md)
    - Source (current, v2): `blueprints/automation/car_tag/v2/car_tag.yaml`
    - Legacy v1: `blueprints/automation/car_tag/v1/car_tag.yaml`
    - Example: `examples/car_tag/car_tag_automation.yaml`

17. [Light Brightness Window](./light_brightness_window.md)
    - Source: `blueprints/automation/light_brightness_window/v1/light_brightness_window.yaml`
    - Examples: `examples/light_brightness_window/witb_room_automation.yaml`, `examples/light_brightness_window/standalone_automation.yaml`

18. [Z-Wave Scene Switch](./zwave_scene_switch.md)
    - Source: `blueprints/automation/zwave_scene_switch/v1/zwave_scene_switch.yaml`
    - Example: `examples/zwave_scene_switch/living_room_automation.yaml`

19. [Curtains & Blinds](./curtains_and_blinds.md)
    - Source: `blueprints/automation/curtains_and_blinds/v1/curtains_and_blinds.yaml`
    - Example: `examples/curtains_and_blinds/living_room_automation.yaml`

20. [Holiday Lights](./holiday_lights.md)
    - Source: `blueprints/automation/holiday_lights/v1/holiday_lights.yaml`
    - Example: `examples/holiday_lights/exterior_lights_automation.yaml`

21. [Zooz ZEN37 Wall Remote](./zooz_zen37_remote.md)
    - Source: `blueprints/automation/zooz_zen37_remote/v1/zooz_zen37_remote.yaml`
    - Example: `examples/zooz_zen37_remote/living_room_automation.yaml`

22. [Air Purifier Group Reconciler](./air_purifier.md)
    - Source: `blueprints/automation/air_purifier/v1/air_purifier.yaml`

23. [Camera Person Alert](./camera_person_alert.md)
    - Source: `blueprints/automation/camera_person_alert/v1/camera_person_alert.yaml`

24. [Smart Vents - Flair](./flair.md)
    - Source: `blueprints/automation/flair/v1/flair.yaml`

25. [HVAC Smart Vent by Room Temperature](./hvac_smart_vent_by_room_temp.md)
    - Source: `blueprints/automation/hvac_smart_vent_by_room_temp/hvac_smart_vent_by_room_temp.yaml`

26. [Light Inferred From Lux Delta](./lux_sensor_sync.md)
    - Source: `blueprints/automation/lux_sensor_sync/v1/lux_sensor_sync.yaml`
    - Companion helpers template: `blueprints/automation/lux_sensor_sync/v1/lux_sensor_sync_package_template.yaml`

27. [Ratgdo 2.5i](./ratgdo.md)
    - Source (current): `blueprints/automation/ratgdo/v2/ratgdo_25i.yaml`
    - Legacy v2.1.3: `blueprints/automation/ratgdo/v2/ratgdo_2.5i.yaml`
    - Example: `examples/ratgdo/ratgdo_automation.yaml`

28. [Proximity Garage Opener & Proximity Test](./real_automatic_garage_door_opener.md)
    - Sources: `blueprints/automation/real_automatic_garage_door_opener/v1/proximity_garage_opener.yaml`, `blueprints/automation/real_automatic_garage_door_opener/v1/proximity_test.yaml`
    - Companion helpers: `blueprints/automation/real_automatic_garage_door_opener/v1/proximity_garage_opener_helpers.yaml`

29. [WITB+ Actions - Lights (v3) (deprecated)](./witb_plus_actions_lights.md)
    - Source: `blueprints/automation/witb_plus_actions_lights_fan/v3/witb_plus_actions_lights.yaml`

30. [WITB+ Actions Tag Cleanup](./witb_plus_actions_cleanup.md)
    - Source: `blueprints/automation/witb_plus_actions_lights_fan/v3/witb_plus_actions_cleanup.yaml`

31. [Zooz All Light Switch (Modified) (Deprecated)](./zooz_all_light_switch_modified.md)
    - Source: `blueprints/automation/zooz_all_light_switch_modified/v1/zooz-all.yaml`
    - Example: `examples/zooz/zooz_automation.yaml`

32. [HAIR Ceiling Fan Remote Sync](./hair_ceiling_fan_remote_sync.md)
    - Source: `blueprints/automation/hair_ceiling_fan_remote_sync/v1/hair_ceiling_fan_remote_sync.yaml`
    - Examples: `examples/hair_ceiling_fan_remote_sync/living_room_automation.yaml`, `examples/hair_ceiling_fan_remote_sync/per_speed_automation.yaml`

33. [UPS Alerts (NUT)](./ups_alerts.md)
    - Source: `blueprints/automation/ups_alerts/v1/ups_alerts.yaml`
    - Companion sensors template: `blueprints/automation/ups_alerts/v1/ups_status_package_template.yaml`
    - Example: `examples/ups_alerts/example_ups_automation.yaml`

34. [Door Open Light](./door_open_light.md)
    - Source: `blueprints/automation/door_open_light/v1/door_open_light.yaml`
    - Example: `examples/door_open_light/example_door_open_light_automation.yaml`

35. [Halo Display Sync](./halo_display_sync.md)
    - Source: `blueprints/automation/halo_display_sync/v1/halo_display_sync.yaml`
    - Example: `examples/halo_display_sync/example_halo_display_sync_automation.yaml`

36. [CO2 Ventilation](./co2_ventilation.md)
    - Source: `blueprints/automation/co2_ventilation/v1/co2_ventilation.yaml`
    - Examples: `examples/co2_ventilation/example_co2_ventilation_automation.yaml`, `examples/co2_ventilation/example_co2_day_profile_automation.yaml`, `examples/co2_ventilation/example_window_ventilation_automation.yaml`

37. [Scheduled Device Restart](./scheduled_device_restart.md)
    - Source: `blueprints/automation/scheduled_device_restart/v1/scheduled_device_restart.yaml`
    - Example: `examples/scheduled_device_restart/example_scheduled_device_restart_automation.yaml`

38. [Smart Bulb Mode Keeper](./smart_bulb_mode_keeper.md)
    - Source: `blueprints/automation/smart_bulb_mode_keeper/v1/smart_bulb_mode_keeper.yaml`
    - Example: `examples/smart_bulb_mode_keeper/example_smart_bulb_mode_keeper_automation.yaml`

## Script Blueprints

1. [WITB Lights ON Hook (VZW31-SN)](./witb_lights_on_hook_vzw31_sn.md)
   - Source: `blueprints/script/witb_switch_light_profiles/v1/witb_lights_on_hook_vzw31sn.yaml`

2. [WITB Lights OFF Hook (VZW31-SN)](./witb_lights_off_hook_vzw31_sn.md)
   - Source: `blueprints/script/witb_switch_light_profiles/v1/witb_lights_off_hook_vzw31sn.yaml`

3. [WITB Lights Hooks Combined Overview](./witb_lights_hooks.md)
   - Covers both ON and OFF hook profiles.

4. [WITB Lights ON Hook (ZEN71)](./witb_lights_on_hook_zen71.md)
   - Source: `blueprints/script/witb_switch_light_profiles/v1/witb_lights_on_hook_zen71.yaml`

5. [WITB Lights OFF Hook (ZEN71)](./witb_lights_off_hook_zen71.md)
   - Source: `blueprints/script/witb_switch_light_profiles/v1/witb_lights_off_hook_zen71.yaml`

6. [HAIR Ceiling Fan Send](./hair_ceiling_fan_send.md)
   - Source: `blueprints/script/hair_ceiling_fan_send/v1/hair_ceiling_fan_send.yaml`
   - Examples: `examples/hair_ceiling_fan_send/living_room_scripts.yaml`, `examples/hair_ceiling_fan_send/per_speed_scripts.yaml`

7. [Set group state](./group_set_state.md)
   - Source: `blueprints/script/group_set_state/v1/group_set_state.yaml`
   - Example: `examples/group_set_state/room_group_scripts.yaml`

8. [Group toggle](./group_toggle.md)
   - Source: `blueprints/script/group_toggle/v1/group_toggle.yaml`
   - Example: `examples/group_toggle/night_guides_scripts.yaml`

9. [Leave and arm with checks](./away_arm_check.md)
   - Source: `blueprints/script/away_arm_check/v1/away_arm_check.yaml`
   - Example: `examples/away_arm_check/leave_home_scripts.yaml`

10. [Restart Hook Test](./restart_hook_test.md)
   - Source: `blueprints/script/restart_hook_test/v1/restart_hook_test.yaml`
   - Example: `examples/restart_hook_test/restart_hook_test_scripts.yaml`

11. [Restart Smart Bulb Mode](./restart_smart_bulb_mode.md)
   - Source: `blueprints/script/restart_smart_bulb_mode/v1/restart_smart_bulb_mode.yaml`
   - Example: `examples/restart_smart_bulb_mode/restart_smart_bulb_mode_scripts.yaml`

## Relationship

- `WITB+` infers room occupancy.
- `WITB+ Actions` consumes `binary_sensor.<slug>_occupied_effective` and handles lights/fan behavior.
- `Bathroom Fan From Humidity Delta` handles humidity-driven fan control with hysteresis and runtime limits.
- `Vacuum Job Manager` can enable WITB `automation_override` booleans during a cleaning job, then disable them at job end.
- `Vacuum Job Manager` can keep vacuum-job lighting on while cleaning and only turn it off when configured occupancy entities are clear.
- `WITB Transit Room` (v2) is WITB+ 4.4.0 minus doors, for hallways/stairs; its occupancy helper feeds `binary_sensor.<slug>_occupied_effective`, consumed by `WITB Actions V3` exactly like the door-based WITB+ v4 signal. v1 (PIR hold-timer driver) is legacy.
- `WITB+ Bed → Force Occupied` extends WITB+ v4 bedroom occupancy during sleep by driving `force_occupied` — it never initiates occupancy, only holds it while the room is already occupied.
- `WITB Lights Hook Scripts` are optional hook implementations for resilient VZW31-SN smart-bulb control.
- `WITB Lights Hook Scripts` are typically called by ON/OFF hook points in WITB actions flows.
- `Light Brightness Window` dims already-on lights at window start, restores snapshots (or normal brightness) at window end, verifies and retries writes that did not take, and optionally syncs with `WITB+ Actions` by reading the room's `*_actions_*` night/day helpers.
