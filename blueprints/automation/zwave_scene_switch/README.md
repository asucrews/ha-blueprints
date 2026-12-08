# zwave_scene_switch/

Z-Wave JS Central Scene blueprint for Zooz 700/800 Series and Inovelli Red Series switches.

## Current version

**v1 (`1.1.0`)** — see [`v1/README_zwave_scene_switch_v1.md`](v1/README_zwave_scene_switch_v1.md)

## Summary

Maps Z-Wave JS Central Scene events (`zwave_js_value_notification`, `command_class: 91`) from one or more Zooz (`ZEN71`, `ZEN72`, `ZEN76`, `ZEN77`, including `800LR` labels) or Inovelli Red (`LZW30-SN`, `LZW31-SN`, `VZW31-SN`) switches to a consistent set of action sequences (`up_x1`–`up_x5`, `up_held`, `up_released`, `down_x1`–`down_x5`, `down_held`, `down_released`, and `config_x1`), with queued execution and optional override, blocking-entity, and extra-condition gating. No helper entities are required. Note that [`smart_dimmer`](../smart_dimmer/v1/README_smart_dimmer_v1.md) also targets the `VZW31-SN` for dimmer and aux-switch use.

For `VZW31-SN` multi-tap (`x2`–`x5`) scenes, keep **Button Delay Time** (parameter 50) non-zero (`0` = **No delay** / **Instant On** disables paddle multi-taps). **Smart Bulb Mode** (parameter 52) is a load-output setting that keeps the dimmer output at full power for supported lighting loads (smart bulbs) wired to the dimmer, not a scene requirement; for scene-only use where a fan or fixture is powered separately from the switch's load output, parameter 52 does not affect it. Do not wire a fan or other inductive/motor load to the `VZW31-SN`'s load output — Inovelli does not rate the `VZW31-SN` for fans or inductive loads ([Red Series Dimmer Switch manual](https://help.inovelli.com/en/articles/8194492-red-series-dimmer-switch-manual)).
