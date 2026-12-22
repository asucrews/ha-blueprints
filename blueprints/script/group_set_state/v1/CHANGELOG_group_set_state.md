# CHANGELOG — Set group state

## v1.0.0

Initial release.

- Script blueprint (`mode: single`, `max_exceeded: silent`) for turning a group of `light`, `fan`, `switch`, and `input_boolean` entities on or off via `homeassistant.turn_on` / `homeassistant.turn_off`.
- Optional `only_opposite` filter (default `false`) to act only on entities currently in the opposite state (`off` when turning on, `on` when turning off), preventing unintended flips on toggle-controlled devices such as RF ceiling fans.
- Skips service calls cleanly when `entities` is empty or no entities match `only_opposite`.
