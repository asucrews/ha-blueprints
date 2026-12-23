# WITB+ Actions - Lights + Fan (v3)

## Scope

- Source blueprint: `blueprints/automation/witb_plus_actions_lights_fan/v3/witb_plus_actions_lights_fan.yaml`
- Blueprint name: `V3 WITB+ Actions - Lights + Fan (3.8.0)`
- Home Assistant minimum: `2026.12.1`
- Domain: `automation`
- Full behaviour, hook payload contract and helper list: [`README_witb_plus_actions_lights_fan_v3.md`](../../blueprints/automation/witb_plus_actions_lights_fan/v3/README_witb_plus_actions_lights_fan_v3.md)
- Version history: [`CHANGELOG_witb_plus_actions_lights_fan.md`](../../blueprints/automation/witb_plus_actions_lights_fan/v3/CHANGELOG_witb_plus_actions_lights_fan.md)

This blueprint controls the lights and fan of one room from an occupancy sensor, usually
`binary_sensor.<slug>_occupied_effective` from [WITB+ Occupancy](./witb_plus.md) or
[WITB Transit Room](./witb_transit_room.md). It is fully event-driven: waits that would block a run (soft-off, verify,
fan on-delay) use timers. The older v2 blueprint is no longer in the repository; v3 needs the helpers from the v3 package
template (regenerate them).

Related blueprints in the same folder:
- `witb_plus_actions_cleanup.yaml`: clears stuck auto-tags ([`witb_plus_actions_cleanup.md`](./witb_plus_actions_cleanup.md)).
- `witb_plus_actions_lights.yaml`: lights-only variant, deprecated ([`witb_plus_actions_lights.md`](./witb_plus_actions_lights.md)).

## Setup

1. Generate the occupancy helpers for the room (see [WITB+ Occupancy](./witb_plus.md)) and bind them.
2. Generate the actions helpers with the shared generator, from the repo root. The `--key-suffix` keeps this package's key
   different from the occupancy package for the same room:

   ```bash
   python3 blueprints/generate_witb_packages_templated.py \
     --rooms "Office" \
     --key-suffix _witb_actions \
     --template blueprints/automation/witb_plus_actions_lights_fan/v3/witb_plus_actions_lights_fan_package_template.yaml \
     --out packages/witb_actions
   ```

3. Copy the output into your Home Assistant `packages/` folder and reload or restart (feature blocks `lights`, `fan` and
   `night` can be switched off per room; see [`blueprints/rooms.md`](../../blueprints/rooms.md)).
4. Create the automation from the blueprint and bind `occupied_effective` and the helpers
   (`timer.<slug>_actions_*`, `input_number.<slug>_actions_*`, `input_boolean.<slug>_auto_lights_on` and so on).
   [`GETTING_STARTED.md`](../GETTING_STARTED.md) has the full input-to-entity table.

## Input groups

Only `occupied_effective` is required; everything else has a default.

### Core

- `occupied_effective` (required): occupancy `binary_sensor`.
- `automation_override` (default: empty): when ON the automation does nothing.
- `blocking_entities` (default: empty, multiple `input_boolean`): while any is ON, vacancy OFF actions are blocked.
- `startup_cleanup` (default: `true`) and `startup_cleanup_delay` (default: `00:00:15`): cleanup after Home Assistant starts.
- `on_debounce` (default: `00:00:00`): how long occupancy must be ON before the ON actions run.
- `cooldown_timer` (default: empty) and `cooldown_duration` (default: `00:00:30`): use at least 6 s when soft-off or off-verify is enabled.

### Lights

- `lights` (default: empty), `auto_tag_lights` (default: empty; needed for a safe OFF).
- `light_gating_entity` (default: empty): binary sensor or input_boolean that must be ON for lights to turn ON.
- `bed_occupied` (default: empty) and `suppress_lights_on_when_in_bed` (default: `true`).
- `lights_on_script` / `lights_off_script` (default: empty): hook scripts called instead of `light.turn_on` / `light.turn_off`.
- `transition_on` (default: `1`), `transition_on_night` (default: `3`), `transition_off` (default: `2`).
- `lights_soft_off_enabled` (default: `false`) with `soft_off_timer` (default: empty).
- `lights_claim_if_already_on` (default: `true`), `lights_off_delay` (default: `00:02:00`), `manual_off_hold_release` (default: `00:00:00`).

### Lights off verification

- `lights_off_verify_enabled` (default: `true`), `lights_verify_timer` and `lights_verify_attempts_helper` (default: empty).
- `lights_off_verify_delay` (default: `00:00:05`), `lights_off_verify_retries` (default: `3`), `lights_off_verify_retry_interval` (default: `00:00:05`).
- `lights_off_keep_tag_on_failure` (default: `true`).

### Lights on verification (opt-in)

- `lights_on_verify_enabled` (default: `false`), `lights_on_verify_timer` and `lights_on_verify_attempts_helper` (default: empty).
- `lights_on_verify_delay` (default: `00:00:05`), `lights_on_verify_retries` (default: `2`), `lights_on_verify_retry_interval` (default: `00:00:10`), `lights_on_verify_notify` (default: `true`).

### Night profile

- `use_night_profile` (default: `true`), `night_start` (default: `00:00:00`), `night_end` (default: `06:00:00`).
- `night_start_helper`, `night_end_helper` (default: empty): `input_datetime` helpers that override the static times.
- `brightness_day_pct` (default: `100`), `brightness_night_pct` (default: `20`) and the matching `brightness_day_helper`, `brightness_night_helper` (default: empty).

### Fan

- `fan_entity` (default: empty), `fan_switches` (default: empty; switch or light entities), `auto_tag_fan` (default: empty; when set and ON, a confirmed fan transition to `off` — not from `unknown`/`unavailable`, with all fan targets off — clears the tag and cancels an active `fan_runon_timer`).
- `fan_vacancy_gate_entity` (default: empty): binary sensor that must be ON before the fan may turn OFF on vacancy.
- `fan_turn_on_on_occupy` (default: `true`), `fan_turn_off_on_vacant` (default: `true`), `fan_claim_if_already_on` (default: `true`, applies to `fan_entity` and `fan_switches`), `fan_disable_during_night` (default: `false`).
- `fan_manual_off_window` (default: `60` seconds, 0–600): a fan target switched off by hand any time after occupancy starts, or within this window before it (this covers short occupancy dropouts), stays off until vacancy. `0` only covers offs since occupancy went on. The next entry after vacancy, once the window has passed, starts the fan normally. Limits: an automation run by a trigger without context, a fan back from `unavailable` to `off`, an off reported more than about 5 s after the command, and any off in about the window's length after a Home Assistant or device-integration restart can each look like a manual off; each only skips one automatic start.

### Fan timing

- `fan_on_delay_timer` (default: empty), `fan_on_delay` (default: `00:00:00`), `fan_on_delay_seconds_helper` (default: empty).
- `fan_runon_timer` (default: empty), `fan_runon_duration` (default: `00:10:00`), `fan_runon_minutes_helper` (default: empty), `fan_runon_starts_after_lights_off` (default: `true`).

### Fan speed profile

- `fan_use_night_profile` (default: `false`).
- `fan_percentage_day`, `fan_percentage_night` (default: `0`, meaning no percentage is set) and the matching `fan_percentage_day_helper`, `fan_percentage_night_helper` (default: empty).
- `fan_preset_day`, `fan_preset_night` (default: empty).
