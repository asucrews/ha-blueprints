# holiday_lights/

Holiday Lights automation blueprint.

## Current version

**v1 (`1.1.1`)** — see [`v1/README_holiday_lights_v1.md`](v1/README_holiday_lights_v1.md)

## Summary

Applies configured monthly RGB colours to lights that are already ON during a
daily colour window (default `12:00:00` to `00:00:00`), switches ON lights to
white outside that window, re-applies the colour when white mode is selected
during colour hours, optionally drives a moving LIFX theme effect on a single
LIFX light, verifies commanded states with up to two retries (warning via
`system_log.write` if anything still misses), and enforces override, blocker,
and extra-condition controls. Never turns on a light that is OFF.
