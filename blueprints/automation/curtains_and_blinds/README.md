# curtains_and_blinds/

Curtains & Blinds automation blueprint.

## Current version

**v1 (`1.0.1`)** — see [`v1/README_curtains_and_blinds_v1.md`](v1/README_curtains_and_blinds_v1.md)

## Summary

Opens position-based curtains and tilts optional tilt-only blinds on a morning
weekday/weekend schedule (selected by a workday `binary_sensor` and optionally
gated by `open_conditions`), closes them when `sun.sun` `elevation` crosses
below a configurable threshold while setting, retries only groups that have not
yet reached the target state (stopping early once done), recovers open covers on
startup, reload, or gating release during evening/night, and enforces override,
blocker, and extra-condition controls.
