# lux_sensor/

LUX Sensor Stable automation blueprint.

## Current version

**v1 (`1.2.1`)** — see [`v1/README_lux_sensor_v1.md`](v1/README_lux_sensor_v1.md)

## Summary

Evaluates a configured illuminance (`lux`) sensor on updates, startup, reload, and override/blocker release; optionally waits `lux_sensor_delay` seconds before reading current states; selects day or night lux thresholds based on `night_entity` and optional `cover_blind` / `cover_curtain` `closed` states; optionally holds via `hold_seconds`; and writes `100` or `0` to a target `input_number` helper only when the value actually changes.
