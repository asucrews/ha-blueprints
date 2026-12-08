# zwave_scene_switch/

Z-Wave JS Central Scene blueprint for Zooz 700/800 Series and Inovelli Red Series switches.

## Current version

**v1 (`1.0.0`)** — see [`v1/README_zwave_scene_switch_v1.md`](v1/README_zwave_scene_switch_v1.md)

## Summary

Maps Z-Wave JS Central Scene events (`zwave_js_value_notification`, `command_class: 91`) from one or more Zooz (`ZEN71`, `ZEN72`, `ZEN76`, `ZEN77`, including `800LR` labels) or Inovelli Red (`LZW30-SN`, `LZW31-SN`) switches to a consistent set of action sequences (`up_x1`–`up_x5`, `up_held`, `up_released`, `down_x1`–`down_x5`, `down_held`, `down_released`, and `config_x1`), with queued execution and optional override, blocking-entity, and extra-condition gating. No helper entities are required.
