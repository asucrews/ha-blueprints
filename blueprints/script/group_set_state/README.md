# group_set_state/

Set group state script blueprint.

## Current version

**v1 (`1.0.0`)** — see [`v1/README_group_set_state_v1.md`](v1/README_group_set_state_v1.md)

## Summary

Turns a list of entities (`light`, `fan`, `switch`, `input_boolean`) on or off via `homeassistant.turn_on` or `homeassistant.turn_off`. Optionally restricts the command to entities currently in the opposite state (`only_opposite`), which avoids flipping devices whose RF power code is a toggle.
