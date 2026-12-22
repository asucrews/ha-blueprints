# CHANGELOG — Group toggle

## v1.0.0

Initial release.

- Script blueprint (`mode: single`, `max_exceeded: silent`) to toggle a group of `light` entities together: turns all off when any light is `on`, otherwise turns all on.
- Optional `brightness_pct` (0–100, `0` omits) and `color_temp_kelvin` (0 or 2000–6500, `0` omits) sent only when non-zero on turn-on.
- Stops cleanly with no service call when `lights` is empty.
