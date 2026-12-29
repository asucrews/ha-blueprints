# restart_smart_bulb_mode/

Restart Smart Bulb Mode script blueprint.

## Current version

**v1 (1.0.2)** — see [`v1/README_restart_smart_bulb_mode_v1.md`](v1/README_restart_smart_bulb_mode_v1.md)

## Summary

Pre/post-restart hook pair for the Restart Hooks integration: takes the configured Z-Wave wall switches out of smart bulb mode before a restart (so the paddles keep working while Home Assistant is down) and puts them back after startup, restoring each bulb's pre-restart on/off state from a mask kept in an `input_text` helper.
