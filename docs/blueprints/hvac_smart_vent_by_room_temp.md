# HVAC Smart Vent by Room Temperature

Implementation documentation for `hvac_smart_vent_by_room_temp.yaml` (`v1.0.0`).

## Scope

Controls a room smart vent (`cover.set_cover_tilt_position`: `100` = open, `0` = closed) using a thermostat's `hvac_action` attribute and a room temperature sensor. Designed for thermostats in Auto mode that switch between heating, cooling, and idle.

- **Does:** Open or close the vent cover with hysteresis thresholds separately for `cooling` and `heating`, leave the vent alone during `idle`, skip runs when the room temperature sensor is `unknown`/`unavailable`/`none`/empty, and avoid redundant tilt calls when already open/closed.
- **Does not:** Use a `v1/` subfolder (kept at its original root path to preserve existing import URLs).

## Source

- Blueprint: `blueprints/automation/hvac_smart_vent_by_room_temp/hvac_smart_vent_by_room_temp.yaml`
- Blueprint README: `blueprints/automation/hvac_smart_vent_by_room_temp/README.md`
- Changelog: `blueprints/automation/hvac_smart_vent_by_room_temp/CHANGELOG_hvac_smart_vent_by_room_temp.md`

## Min HA Version

not declared

## Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `climate_entity` | `entity` (`climate`) | required | Thermostat climate entity whose `hvac_action` attribute is tracked |
| `room_temperature_sensor` | `entity` (`sensor`) | required | Temperature sensor for the room |
| `vent_cover` | `entity` (`cover`) | required | Smart vent cover entity controlled via tilt position |
| `cooling_close_temp` | `number` (`60–90`, °F) | `77.5` | Close vent at or below this temperature while cooling |
| `cooling_open_temp` | `number` (`60–90`, °F) | `78.5` | Open vent at or above this temperature while cooling |
| `heating_open_temp` | `number` (`50–80`, °F) | `70.5` | Open vent at or below this temperature while heating |
| `heating_close_temp` | `number` (`50–80`, °F) | `71.5` | Close vent at or above this temperature while heating |

## Behavior

- **Mode:** `restart`.
- **Triggers:** `hvac_action` attribute changes on `climate_entity`, state changes on `room_temperature_sensor`, and `homeassistant` `start`.
- **Condition:** Requires `room_temperature_sensor` state not in `['unknown', 'unavailable', 'none', '']`.
- **Actions (`choose`):**
  - `hvac_action == 'cooling'` and `room_temp >= cooling_open_temp` and not fully open (`vent_tilt < 100`) → `cover.set_cover_tilt_position` (`100`).
  - `hvac_action == 'cooling'` and `room_temp <= cooling_close_temp` and open → `cover.set_cover_tilt_position` (`0`).
  - `hvac_action == 'heating'` and `room_temp <= heating_open_temp` and not fully open → `cover.set_cover_tilt_position` (`100`).
  - `hvac_action == 'heating'` and `room_temp >= heating_close_temp` and open → `cover.set_cover_tilt_position` (`0`).
  - `idle` or within deadband → no action.

## Setup Order

1. Install `blueprints/automation/hvac_smart_vent_by_room_temp/hvac_smart_vent_by_room_temp.yaml`.
2. Create an automation from `HVAC Smart Vent by Room Temperature (1.0.0)`.
3. Bind `climate_entity` (e.g. `climate.example_thermostat`), `room_temperature_sensor` (e.g. `sensor.example_room_temperature`), and `vent_cover` (e.g. `cover.example_room_vent`), and adjust the heating/cooling thresholds if needed.
