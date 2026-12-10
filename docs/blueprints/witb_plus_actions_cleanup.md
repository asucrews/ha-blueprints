# WITB+ Actions Tag Cleanup

Implementation documentation for `witb_plus_actions_cleanup.yaml` (`v1.0.2`).

## Scope

Belt-and-suspenders soak check that clears stuck `auto_tag_lights` and `auto_tag_fan` `input_boolean` helpers in WITB+ Actions rooms when all controlled devices are already OFF.

- **Does:** Wait `lights_cleanup_delay` (default 5 min) and `fan_cleanup_delay` (default 20 min) after `occupied_effective` goes `off`; clear `auto_tag_lights` if it is ON and all configured `lights` are OFF; clear `auto_tag_fan` if it is ON, `fan_entity` and `fan_switches` are OFF, and `fan_runon_timer` is not `active`. Skip the lights or fan branch cleanly when its tag input is left empty (`''`).
- **Does not:** Turn off any lights or fans (only turns off stuck tag booleans), or clear `auto_tag_fan` while `fan_runon_timer` is active.

## Source

- Blueprint: `blueprints/automation/witb_plus_actions_lights_fan/v3/witb_plus_actions_cleanup.yaml`
- Changelog: `blueprints/automation/witb_plus_actions_lights_fan/v3/CHANGELOG_witb_plus_actions_cleanup.md`
- Family v3 README: `blueprints/automation/witb_plus_actions_lights_fan/v3/README_witb_plus_actions_lights_fan_v3.md`

## Min HA Version

`2026.12.1`

## Inputs

| Section | Input | Type | Default | Purpose |
|---|---|---|---|---|
| `core` | `occupied_effective` | `entity` (`binary_sensor`) | required | Room WITB+ effective occupancy sensor (`binary_sensor.example_room_occupied_effective`) |
| `core` | `automation_override` | `entity` (`input_boolean`) | `""` | Optional override helper; when ON, cleanup is skipped |
| `lights_cleanup` | `auto_tag_lights` | `entity` (`input_boolean`) | `""` | Lights auto-tag boolean; empty skips lights cleanup |
| `lights_cleanup` | `lights` | `entity` (`light`, multiple) | `[]` | Room lights checked to confirm all are OFF before clearing tag |
| `lights_cleanup` | `lights_cleanup_delay` | `duration` | `00:05:00` | Vacancy soak delay before checking `auto_tag_lights` |
| `fan_cleanup` | `auto_tag_fan` | `entity` (`input_boolean`) | `""` | Fan auto-tag boolean; empty skips fan cleanup |
| `fan_cleanup` | `fan_entity` | `entity` (`fan`) | `""` | Optional room `fan.*` entity checked OFF before clearing tag |
| `fan_cleanup` | `fan_switches` | `entity` (`switch` / `light`, multiple) | `[]` | Optional fan switch entities checked OFF before clearing tag |
| `fan_cleanup` | `fan_runon_timer` | `entity` (`timer`) | `""` | Optional run-on timer; cleanup skips while `active` |
| `fan_cleanup` | `fan_cleanup_delay` | `duration` | `00:20:00` | Vacancy soak delay before checking `auto_tag_fan` |

## Behavior

- **Mode:** `single` (`max_exceeded: silent`).
- **Triggers:**
  - `lights_tag_check`: `occupied_effective` `to: "off"` for `lights_cleanup_delay`.
  - `fan_tag_check`: `occupied_effective` `to: "off"` for `fan_cleanup_delay`.
- **Condition:** Re-confirms `occupied_effective` is still `off` and `automation_override` is not ON.
- **Actions (`choose`):**
  - `lights_tag_check`: if `auto_tag_lights` is configured and `on` and all `lights` are OFF, calls `input_boolean.turn_off` on `auto_tag_lights`.
  - `fan_tag_check`: if `auto_tag_fan` is configured and `on`, `fan_entity` and `fan_switches` are OFF, and `fan_runon_timer` is not `active`, calls `input_boolean.turn_off` on `auto_tag_fan`.

## Setup Order

1. Install `blueprints/automation/witb_plus_actions_lights_fan/v3/witb_plus_actions_cleanup.yaml`.
2. Create an automation from `WITB+ Actions Tag Cleanup (1.0.2)` per room.
3. Bind `occupied_effective`, `automation_override`, and the lights/fan entities and tags matching that room's WITB+ Actions automation (leaving fan inputs empty in rooms without a fan).
4. Ensure `lights_cleanup_delay` exceeds `lights_off_verify_delay + (retries * retry_interval)` and `fan_cleanup_delay` exceeds `lights_off_delay + max fan_runon_minutes + buffer`.
