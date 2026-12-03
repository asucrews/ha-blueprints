# 6_speed_fan/

6 Speed Ceiling Fan Remote RF automation blueprint.

## Current version

**v1** — see [`v1/README_6_speed_fan_v1.md`](v1/README_6_speed_fan_v1.md)

## Summary

Listens for ESPHome RF receiver events (`esphome.rf_code_received` by default) matching a configured RF protocol and 9 button codes (light toggle, fan toggle, preset speeds `1`–`6`, and direction toggle), updating the corresponding `input_boolean` and `input_select` helper entities.
