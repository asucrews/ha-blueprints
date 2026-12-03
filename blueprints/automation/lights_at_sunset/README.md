# lights_at_sunset/

Lights Based on Sun (Offset Restore) automation blueprint.

## Current version

**v1** — see [`v1/README_lights_at_sunset_v1.md`](v1/README_lights_at_sunset_v1.md)

## Summary

Turns three groups of exterior lights (primary, secondary, and optional accent lights) on 45 minutes before sunset (and at an optional fixed daily time), turns them off 45 minutes after sunrise, and restores the primary/accent or secondary groups if manually turned off while `sun_phase_sensor` is in state `"night"`.
