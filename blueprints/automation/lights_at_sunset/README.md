# lights_at_sunset/

Lights Based on Sun (Offset Restore) automation blueprint.

## Current version

**v1 (`1.2.0`)** — see [`v1/README_lights_at_sunset_v1.md`](v1/README_lights_at_sunset_v1.md)

## Summary

Turns three groups of exterior lights (primary, secondary, and optional accent lights) on around sunset (and at an optional fixed daily time) and off around sunrise at configurable offsets and brightness/kelvin settings, restores the primary/accent or secondary groups if turned off while `sun_phase_sensor` is `"night"`, reconciles light groups with off lights during `"night"` at Home Assistant startup, automation reload, or gating release, and supports override, blocker, and extra-condition controls.
