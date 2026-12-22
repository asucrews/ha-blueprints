# Group toggle

Implementation documentation for `group_toggle.yaml` (`v1.0.0`).

## Source

- Blueprint: `blueprints/script/group_toggle/v1/group_toggle.yaml`
- Family README: `blueprints/script/group_toggle/README.md`
- Version README: `blueprints/script/group_toggle/v1/README_group_toggle_v1.md`
- Changelog: `blueprints/script/group_toggle/v1/CHANGELOG_group_toggle.md`
- Example: `examples/group_toggle/night_guides_scripts.yaml`
- Runtime test: `tests/group_toggle_runtime.py`

## Scope

Keeps a group of lights synchronized on toggle instead of inverting mixed states per light.

- **Does:** Turn all configured `lights` off if any light in the list is `on`; otherwise turn all configured `lights` on, sending `brightness_pct` and/or `color_temp_kelvin` only when configured above `0`.
- **Does not:** Toggle individual lights independently, use `0` brightness as a dim level, or retry failed commands.

## Min HA Version

`2026.12.1` (uses `action:` syntax and collapsible input sections).

## Inputs

### Lights

| Input | Type | Default | Purpose |
|---|---|---|---|
| `lights` | `entity` (`light`, multiple) | required | Group of lights to toggle together |

### Turn-on settings (optional)

| Input | Type | Default | Purpose |
|---|---|---|---|
| `brightness_pct` | `number` (`0–100`, `%`) | `0` | Brightness % sent on turn-on (`0` omits `brightness_pct`) |
| `color_temp_kelvin` | `number` (`0–6500`, `K`) | `0` | Color temperature in Kelvin sent on turn-on (`0` omits `color_temp_kelvin`; typically `2000–6500`) |

## Behavior

- **Mode:** `single` (`max_exceeded: silent`) so overlapping toggles cannot collide.
- **Any light `on`:** Calls `light.turn_off` targeting the entire `lights` list.
- **No light `on`:** Calls `light.turn_on` targeting the entire `lights` list with only the non-zero keys from `brightness_pct` and `color_temp_kelvin`.
- **Empty `lights`:** Stops cleanly without calling any service.

## Setup Order

1. Install `blueprints/script/group_toggle/v1/group_toggle.yaml` into Home Assistant (`blueprints/script/<namespace>/group_toggle.yaml`).
2. Create a script instance from `Group toggle (1.0.0)`.
3. Select `lights` and optionally set `brightness_pct` and `color_temp_kelvin` (leave `0` to turn on at each light's previous/default state).
