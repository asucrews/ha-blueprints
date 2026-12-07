# 6_speed_fan/

6 Speed Ceiling Fan Remote RF automation blueprint.

## Current version

**v1** — see [`v1/README_6_speed_fan_v1.md`](v1/README_6_speed_fan_v1.md)

## Summary

Listens for ESPHome RF receiver events (`esphome.rf_code_received` by default) matching an RF protocol (`0` for any, or `1`–`12`) and up to 9 button code lists (light toggle, fan power toggle, preset speeds `1`–`6`, and direction toggle), updating the configured `input_boolean`, `input_number`, and `input_select` helper entities with optional echo filtering and override/blocker/condition gating.
