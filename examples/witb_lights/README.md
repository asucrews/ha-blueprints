# WITB Lights Hook Scripts Examples (VZW31-SN)

Blueprint sources:
- `blueprints/script/witb_switch_light_profiles/v1/witb_lights_on_hook_vzw31sn.yaml`
- `blueprints/script/witb_switch_light_profiles/v1/witb_lights_off_hook_vzw31sn.yaml`

## Files

- `office_witb_lights_scripts.yaml`
- `witb_actions_binding_snippet.yaml`

## How To Use

1. Create script entities from `office_witb_lights_scripts.yaml` (or copy/tune inputs for your room).
2. In WITB+ Actions automation, set:
   - `lights_on_script`
   - `lights_off_script`
3. Use `witb_actions_binding_snippet.yaml` as a template for that automation input block.
