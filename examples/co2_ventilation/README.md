# CO2 Ventilation Examples

Blueprint source:
- `blueprints/automation/co2_ventilation/v1/co2_ventilation.yaml`
- [`blueprints/automation/co2_ventilation/v1/co2_ventilation_package_template.yaml`](../../blueprints/automation/co2_ventilation/v1/co2_ventilation_package_template.yaml)

Files:
- `example_co2_ventilation_automation.yaml` — bedroom CO2 + nightly schedule automation using placeholder entities.
- `example_co2_day_profile_automation.yaml` — bedroom CO2 automation with the day profile on (night settings inside the sleep window, day settings outside it) using placeholder entities.
- `example_window_ventilation_automation.yaml` — open-window ventilation automation with `co2_enabled: false`, `schedule_enabled: false`, an `open_co2_floor` (`500 ppm`), and an `open_co2_floor_band` (`50 ppm`) using placeholder entities.

Required `input_text` helper (add one per automation instance to a package or `configuration.yaml`, omitting `initial:` so state survives restarts):

```yaml
input_text:
  bedroom_co2_ventilation_state:
    name: Bedroom CO2 Ventilation State
    max: 255
    icon: mdi:fan-clock
```

How to use:
1. Create the `input_text` helper above (max length `255`, no `initial:` value) from [`blueprints/automation/co2_ventilation/v1/co2_ventilation_package_template.yaml`](../../blueprints/automation/co2_ventilation/v1/co2_ventilation_package_template.yaml) (replacing `room_slug` / `Room Friendly Name`) and reload Input texts.
2. Copy `example_co2_ventilation_automation.yaml`, `example_co2_day_profile_automation.yaml`, or `example_window_ventilation_automation.yaml` into your automations. Replace the WHOLE `use_blueprint.path` with the installed path (for a standard GitHub import: `asucrews/co2_ventilation.yaml`), and replace the placeholder entities with your room's CO2 sensor (optional for open-sensor or scheduled-only setups), exhaust fans and/or `climate` thermostat entities (`hvac_fans` — configure `fans`, `hvac_fans`, or both, adjust `hvac_fan_on_mode` / `hvac_fan_off_mode` to match your thermostat's `fan_modes`, and set `hvac_peer_states` to the other rooms' `run_state` helpers when multiple instances share a thermostat), optional `open_sensors`, and helper.
