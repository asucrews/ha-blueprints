# light_brightness_window/

Light Brightness Window blueprint.

## Current version

**v1** — see [`v1/README_light_brightness_window_v1.md`](v1/README_light_brightness_window_v1.md)

## Summary

Applies a target brightness across selected dimmable lights for a daily time window (`window_start` to `window_end`), then restores each light to its pre-window snapshot (or `normal_brightness_pct` if it was off at window start). Works standalone with static values or alongside WITB+ Actions by reading the same shared helpers (`room_slug_actions_*`), with optional device turn-on level (`number.*`) synchronization, occupancy deferral/reapply, outside-window turn-on correction, and layered override/blocking/context controls.
