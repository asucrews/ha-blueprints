# co2_ventilation/

CO2 Ventilation blueprint.

## Current version

**v1** — see [`v1/README_co2_ventilation_v1.md`](v1/README_co2_ventilation_v1.md)

## Summary

Runs one or more exhaust fans and/or thermostat HVAC fans (`fan_mode`) when a room CO2 sensor exceeds a threshold during a configurable sleep window, on an optional daily scheduled flush, or while configured open sensors (for example windows or doors) remain open (optionally gated by a CO2 floor and hysteresis band). Persists active run state, deadlines, cooldowns, and open-sensor max-run lock state in a dedicated `input_text` helper so runs survive Home Assistant restarts and automation reloads, and tracks per-device ownership (including optional peer coordination across instances sharing a thermostat) so it never turns off an exhaust fan or resets a thermostat fan mode that was already on, peer-owned, or manually changed.
