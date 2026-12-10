# witb_plus_actions_lights_fan/

WITB+ Actions - Lights + Fan blueprint.

## Current version

**v3** — see [`v3/README_witb_plus_actions_lights_fan_v3.md`](v3/README_witb_plus_actions_lights_fan_v3.md)

## Summary

Pairs with `witb_plus/v4` or `witb_transit_room/v2` (any source of `binary_sensor.<slug>_occupied_effective`) to drive light and fan behavior based on room occupancy. Supports brightness profiles, external light/fan gating, and timer-driven soft-off/verify/run-on flows.

The `v3/` folder also holds `witb_plus_actions_cleanup.yaml` (clears stuck auto-tags) and the deprecated lights-only `witb_plus_actions_lights.yaml`.
