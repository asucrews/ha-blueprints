# Lux Sensor Sync Examples

Blueprint source:
- `blueprints/automation/lux_sensor_sync/v1/lux_sensor_sync.yaml`

Companion package template:
- `blueprints/automation/lux_sensor_sync/v1/lux_sensor_sync_package_template.yaml`

## Files

- `rooms_lux.example.yaml` — rooms config for the package generator
- `assign_areas_lux.py` — assigns areas to the generated entities (git-ignored, not in the repo: the generator writes it only when the config sets `areas_script` (the example does) and at least one room has an `area:` whose generated package contains entities to assign).
- `office_lux_sync_automation.yaml` — automation example

## How To Use

1. **Generate the package** (there is no pre-rendered package file here):
   - Copy `rooms_lux.example.yaml` next to the original (keep it in the same folder, or adjust its `template:` and `out:` paths) and edit it with your rooms and sensor entity IDs
   - Run from the repo root: `python3 blueprints/generate_witb_packages_templated.py --config examples/lux_sensor_sync/<your copy>` (the example config writes to `packages/lux/` in the repo root; `--out` overrides it)
   - Copy the output to your HA packages folder
   - Create the inferred-light `input_boolean` yourself; the package does not create it
2. Ensure packages are loaded with `!include_dir_merge_named`.
3. Copy the automation YAML and update:
   - `use_blueprint.path`: replace the whole `path` with the installed blueprint path (after a standard GitHub import: `<owner>/<filename>.yaml`, e.g. `asucrews/<filename>.yaml`), not just the namespace
   - `delta_sensor` — `sensor.<room_slug>_lux_delta` (from the package)
   - `light_boolean` — `input_boolean.<room_slug>_fan_light_inferred` (a helper you create)
4. Paste into your `automations.yaml` or HA YAML editor.

## Notes

- The package produces `sensor.<slug>_lux_baseline` and `sensor.<slug>_lux_delta`.
- The automation consumes the delta and keeps `light_boolean` in sync with the physical light state.
- WITB+ Actions v3 `light_gating_entity` accepts only a `binary_sensor`, so wrap `light_boolean` in a template binary sensor before using it as a gate.
- The `__LUX_SENSOR__` token in the rooms file must be filled in per room.
