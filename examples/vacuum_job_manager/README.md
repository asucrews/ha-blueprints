# Vacuum Job Manager v1 Examples

Blueprint source:
- `blueprints/automation/vacuum_job_manager/v1/vacuum_job_manager.yaml`

## Files

- `rooms_vacuum.example.yaml`: generator config for the helper package (its `Roomba` entry produces the helper names the automation binds).
- `assign_areas_vacuum.py`: assigns areas to the generated helpers (git-ignored, not in the repo: the generator writes it only when the config sets `areas_script` (the example does) and at least one room has an `area:` whose generated package contains entities to assign).
- `roomba_vacjob_automation.yaml`: example automation for the `Roomba` unit (binds every required v1.3 input, including `canceled_counter`).

## How To Use

1. Generate the helper package (there is no ready-made package file here): `python3 blueprints/generate_witb_packages_templated.py --rooms "Roomba" --key-suffix _vacuum --template blueprints/automation/vacuum_job_manager/v1/vacuum_job_manager_package_template.yaml --out packages/vacuum`.
2. Ensure packages are enabled (`!include_dir_merge_named`).
3. Create automation from `roomba_vacjob_automation.yaml` and update:
   - `use_blueprint.path`: replace the whole `path` with the installed blueprint path (after a standard GitHub import: `<owner>/<filename>.yaml`, e.g. `asucrews/<filename>.yaml`), not just the namespace
   - vacuum entity
   - iRobot mission sensors
   - optional lights/occupancy/WITB override entities
