# WITB+ Actions - Lights + Fan Examples

## v3 (current)

Blueprint source:
- `blueprints/automation/witb_plus_actions_lights_fan/v3/witb_plus_actions_lights_fan.yaml`

### Files

- `rooms_witb_actions_v3.example.yaml` — rooms config for the package generator (key suffix `_witb_actions`)
- `v3_office_actions_automation.yaml`
- `v3_master_bathroom_toilet_actions_automation.yaml`

There are no package files here (`packages/` is git-ignored); generate them from the rooms config.

> **Incomplete / stale:** both `v3_*` automations pass two inputs that the v3 blueprint does not have
> (`fan_skip_on_if_already_on`, `skip_on_if_any_light_on`); remove them. The input names that exist are listed in
> [`docs/blueprints/witb_plus_actions_lights_fan.md`](../../docs/blueprints/witb_plus_actions_lights_fan.md).

### How To Use

1. Generate the helper package from `rooms_witb_actions_v3.example.yaml` (`python3 blueprints/generate_witb_packages_templated.py --config examples/witb_plus_actions_lights_fan/rooms_witb_actions_v3.example.yaml --template blueprints/automation/witb_plus_actions_lights_fan/v3/witb_plus_actions_lights_fan_package_template.yaml --out packages/witb_actions`) and copy it to your Home Assistant packages folder.
2. Ensure packages are loaded with `!include_dir_merge_named`.
3. Copy the automation YAML and update:
   - `use_blueprint.path` with your namespace
   - `occupied_effective` — your WITB+ effective occupancy sensor (`binary_sensor.<slug>_occupied_effective`)
   - entity IDs in `input` to match your room helpers
4. Paste into your `automations.yaml` or HA YAML editor.

> **Note:** v3 has no built-in humidity control or illuminance gate. Wire an external `binary_sensor` into
> `light_gating_entity` (lights may turn on only while it is `on`) and, for a humidity hold,
> `fan_vacancy_gate_entity` (the fan may turn off only while it is `on`).

---

## v2 (legacy, blueprint no longer in the repo)

The v2 blueprint (`witb_plus_actions_lights_fan/v2/`) was removed from the repository, so these files cannot be used
as they are. They are kept only as a reference for the old input names.

### Files

- `rooms_witb_actions.example.yaml` — older rooms config; it points at the same v3 template, but its header comment still lists v2 helper names (`room_slug_brightness_day`, `room_slug_fan_speed_occupied`) that the v3 template does not create
- `office_actions_automation.yaml`
- `master_bathroom_toilet_actions_automation.yaml`

Both automations pass v2-only inputs (for example `force_occupied`, `humidity_entity`, `humidity_high`)
that v3 does not have. Use the `v3_*` examples above for new setups.
