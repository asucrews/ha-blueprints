# Humidity Controlled Fan Examples

Blueprint source:
- `blueprints/automation/humidity_controled_fan/v1/humidity_controled_fan.yaml`

Companion package template:
- `blueprints/automation/humidity_controled_fan/v1/humidity_controled_fan_package_template.yaml`

## Files

- `rooms_humidity.example.yaml` — rooms config for the package generator
- `assign_areas_humidity.py` — assigns areas to the generated entities (git-ignored, not in the repo: the generator writes it only when the config sets `areas_script` (the example does) and at least one room has an `area:` whose generated package contains entities to assign).
- `master_bathroom_humidity_fan_automation.yaml` — automation example

## How To Use

1. **Generate the package** (there is no pre-rendered package file here):
   - Copy `rooms_humidity.example.yaml` next to the original (keep it in the same folder, or adjust its `template:` and `out:` paths) and edit it with your rooms and sensor entity IDs
   - Run from the repo root: `python3 blueprints/generate_witb_packages_templated.py --config examples/humidity_controlled/<your copy>` (the example config writes to `packages/humidity/` in the repo root; `--out` overrides it)
   - Copy the output to your HA packages folder
2. Ensure packages are loaded with `!include_dir_merge_named`.
3. Copy the automation YAML and update:
   - `use_blueprint.path`: replace the whole `path` with the installed blueprint path (after a standard GitHub import: `<owner>/<filename>.yaml`, e.g. `asucrews/<filename>.yaml`), not just the namespace
   - `delta_sensor` — `sensor.<room_slug>_humidity_delta` (from the package)
   - `fan_entity` — your fan switch or relay entity
4. Paste into your `automations.yaml` or HA YAML editor.

## Notes

- The package produces `sensor.<slug>_humidity_baseline` and `sensor.<slug>_humidity_delta`.
- The automation consumes the delta sensor and drives the fan via hysteresis thresholds.
- The `__HUMIDITY_SENSOR__` and `__FAN_ENTITY__` tokens in the rooms file must be filled in — they cannot be derived from the room slug.
