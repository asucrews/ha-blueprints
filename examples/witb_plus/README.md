# WITB+ Examples

Blueprint source:
- `blueprints/automation/witb_plus/v4/witb_plus.yaml`

## Files

- `rooms_witb.example.yaml` — rooms config for the package generator (key suffix `_witb`).
- `office_automation.yaml`
- `master_bathroom_toilet_automation.yaml`

There are no package files here (`packages/` is git-ignored); generate them with the config above.

> **Incomplete / stale:** both automation examples use the old path `witb_plus/v3/witb_plus.yaml` and leave out
> the `exit_eval_timer` input, which WITB+ v4 requires. Set `use_blueprint.path` to the v4 blueprint and add
> `exit_eval_timer: timer.<slug>_exit_eval`, or follow [`docs/GETTING_STARTED.md`](../../docs/GETTING_STARTED.md).

## How To Use

1. Generate the packages (from the repo root):
   `python3 blueprints/generate_witb_packages_templated.py --config examples/witb_plus/rooms_witb.example.yaml --template blueprints/automation/witb_plus/v4/witb_plus_package_template.yaml --out packages/witb`
   and copy the output to your Home Assistant packages folder.
2. Ensure packages are loaded with `!include_dir_merge_named`.
3. Copy automation example YAML and update:
   - `use_blueprint.path`
   - entity IDs in `input`
   - add `exit_eval_timer`
4. Reload helpers, templates, and automations.
