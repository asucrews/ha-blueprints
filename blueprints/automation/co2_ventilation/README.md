# co2_ventilation/

CO2 Ventilation blueprint.

## Current version

**v1** — see [`v1/README_co2_ventilation_v1.md`](v1/README_co2_ventilation_v1.md)

## Summary

Runs one or more exhaust fans when a room CO2 sensor exceeds a threshold during a configurable sleep window, and on an optional daily scheduled flush. Persists active run state, deadlines, and cooldowns in a dedicated `input_text` helper so runs survive Home Assistant restarts and automation reloads, and tracks per-fan ownership so it never turns off a fan it did not turn on.
