# lux_sensor/

LUX Sensor Stable automation blueprint.

## Current version

**v1** — see [`v1/README_lux_sensor_v1.md`](v1/README_lux_sensor_v1.md)

## Summary

Listens to `state_changed` events on a configured illuminance (`lux`) sensor, optionally waits `lux_sensor_delay` seconds, selects day or night lux thresholds based on `night_entity` (and optional `cover_blind` / `cover_curtain` `closed` states), and writes `100` or `0` to a target `input_number` helper.
