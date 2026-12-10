# WITB+ Examples

Blueprint source:
- `blueprints/automation/witb_plus/v4/witb_plus.yaml`

## Files

- `rooms_witb.example.yaml` — rooms config for the package generator (key suffix `_witb`); its rooms include the ones the automations below use.
- `office_automation.yaml` — Office, with an mmWave sensor.
- `master_bathroom_toilet_automation.yaml` — Master Bathroom Toilet, PIR only.

There are no package files here (`packages/` is git-ignored); generate them with the config above.

## How To Use

1. Generate the packages (from the repo root):
   `python3 blueprints/generate_witb_packages_templated.py --config examples/witb_plus/rooms_witb.example.yaml`
   (the config sets the v4 template and writes to `packages/witb/`) and copy the output to your Home Assistant packages folder.
2. Ensure packages are loaded with `!include_dir_merge_named`.
3. Copy automation example YAML and update:
   - `use_blueprint.path`: replace the whole `path` with the installed blueprint path (after a standard GitHub import: `<owner>/<filename>.yaml`, e.g. `asucrews/<filename>.yaml`), not just the namespace
   - the door, motion and mmWave sensor entity IDs in `input` (your own devices; the helpers come from the package)
4. Reload helpers, templates, and automations.
