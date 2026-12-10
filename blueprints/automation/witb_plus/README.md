# witb_plus/

WITB (Wasp-in-the-Box) Occupancy blueprint.

## Current version

**v4** — see [`v4/README_witb_plus_v4.md`](v4/README_witb_plus_v4.md)

## Summary

Infers room occupancy from a seal door, transition doors, PIR motion, and optional mmWave sensor. Drives an occupancy `input_boolean`; the generated helper package provides `binary_sensor.<slug>_occupied_effective`, which WITB+ Actions consumes.
