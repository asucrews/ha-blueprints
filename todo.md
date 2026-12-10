# Documentation TODO

Finished documentation work (examples, validation scripts and workflows, naming standards, getting-started guides)
is in the git history and the closed issues.

## Next

1. Troubleshooting sections
   - Add `Troubleshooting` sections with concrete checks and expected states to:
     - `blueprints/automation/witb_plus_actions_lights_fan/v3/README_witb_plus_actions_lights_fan_v3.md`
     - `docs/blueprints/vacuum_job_manager.md`
     - `docs/blueprints/witb_lights_on_hook_vzw31_sn.md`
     - `docs/blueprints/witb_lights_off_hook_vzw31_sn.md`
   - Suggested coverage:
     - common misbindings
     - helper state mismatches
     - timer/cooldown edge cases
     - unavailable entity handling

2. Migration notes for versioned docs
   - Add `Migration Notes` sections with:
     - behavior changes by version
     - renamed/added inputs
     - safe rollout sequence for existing automations
   - Priority targets:
     - `blueprints/automation/witb_plus_actions_lights_fan/v3/README_witb_plus_actions_lights_fan_v3.md`
     - `docs/blueprints/witb_lights_hooks.md`
