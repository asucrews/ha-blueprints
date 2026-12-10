# witb_switch_light_profiles/

WITB Lights Hook Scripts blueprints (VZW31-SN and ZEN71 profiles).

## Current version

**v1** folder, two profiles:

- Inovelli VZW31-SN switch + smart bulb (hooks v2.4.0) — see [`v1/README_witb_lights_hooks_vzw31sn_v1.md`](v1/README_witb_lights_hooks_vzw31sn_v1.md)
- Zooz ZEN71 switch + smart bulb (hooks v1.0.1) — see [`v1/README_witb_lights_hooks_zen71_v1.md`](v1/README_witb_lights_hooks_zen71_v1.md)

## Summary

Script blueprints providing resilient ON/OFF hooks for smart bulbs behind a wall switch. The VZW31-SN profile handles Smart Bulb Mode recovery, Z-Wave health checks, and recheck loops after power events; the ZEN71 profile works through Smart Switch Mode and, in its ON hook, a relay power-cycle.
