# Bathroom Fan From Humidity Delta

## Scope

- Source blueprint: `blueprints/automation/humidity_controled_fan/v1/humidity_controled_fan.yaml`
- Blueprint name: `Bathroom Fan From Humidity Delta (1.2.0)`
- Home Assistant minimum: `2026.12.1`
- Domain: `automation`

This blueprint controls a bathroom fan from a humidity-delta signal:
- turns ON when delta is above an ON threshold for a short window,
- turns OFF when delta is below an OFF threshold for a longer window,
- enforces minimum runtime and maximum runtime safety limits.

## Required Inputs

- `delta_sensor` (`sensor.*`): humidity delta in percent.
- `fan_entity` (`fan.*`, `switch.*`, or `light.*`): fan control target.

## Tuning Inputs

- `on_threshold` (default: `8`) / `on_for_seconds` (default: `120`)
- `off_threshold` (default: `3`) / `off_for_seconds` (default: `600`)
- `min_run_seconds` (default: `300`)
- `max_run_seconds` (default: `5400`): failsafe, forces the fan off.

## Night Mode and Restart Inputs

- `night_mode_enabled` (default: `false`), `night_start` (default: `22:00:00`), `night_end` (default: `07:00:00`): turn-on is suppressed inside the window; turn-off never is.
- `ha_start_allow_turn_on` (default: `false`): let the startup sync turn the fan on when delta is high.
- `suppress_turn_on_after_sensor_restore` (default: `true`): ignore a turn-on trigger when the delta sensor just came back from `unknown` / `unavailable`.

## Manual-On & Cap Inputs (Optional)

- `owner_tag` (`input_boolean.*`, default: `""`): tracks whether the automation turned the fan on so manual starts are not turned off by humidity drops, failsafe, or startup sync.
- `claim_if_already_on` (default: `false`): if `true` (and `owner_tag` is set), claims an already-on fan when humidity rises above `on_threshold` without calling `turn_on`.
- `manual_max_run_minutes` (default: `0`, `0–1440`): max runtime in minutes for a manually started fan (`0` = disabled).
- `manual_cap_timer` (`timer.*`, default: `""`): timer helper (`restore: true` required) enforcing `manual_max_run_minutes` across HA restarts and reloads.

## Companion Helper Packages

The blueprint expects a usable delta sensor. You can generate helper package scaffolding with:

```bash
python3 blueprints/generate_witb_packages_templated.py \
  --config humidity_rooms.yaml \
  --key-suffix _humidity \
  --template blueprints/automation/humidity_controled_fan/v1/humidity_controled_fan_package_template.yaml \
  --out packages/humidity
```

`humidity_rooms.yaml` lists the rooms and sets the template tokens for each, for example
`tokens: {__HUMIDITY_SENSOR__: sensor.half_bathroom_humidity, __FAN_ENTITY__: fan.half_bathroom_exhaust}`
(see [`README_generate_witb_packages_templated.md`](../../blueprints/README_generate_witb_packages_templated.md)).
The package defines `sensor.<slug>_humidity_baseline` and `sensor.<slug>_humidity_delta`; bind the delta sensor to `delta_sensor`.
