# WITB+ Actions - Lights (v3)

Implementation documentation for `witb_plus_actions_lights.yaml` (`v3.0.3`).

## Scope

Lights-only event-driven action orchestrator for a WITB+ room. Equivalent to `witb_plus_actions_lights_fan.yaml` with all fan inputs and logic removed, for rooms without a fan.

- **Does:** Turn lights ON on occupancy (gated by `light_gating_entity`, `bed_occupied` suppression, and `on_debounce` / `cooldown_timer`), apply day/night brightness and transition profiles or optional `lights_on_script` / `lights_off_script` hooks, support Soft-Off 10% warning (`soft_off_timer`), run timer-driven vacancy OFF verification and retries (`lights_verify_timer`), preserve manual-off hold while occupied, and perform post-restart `startup_cleanup`.
- **Does not:** Control any fan entities or fan run-on timers (use `witb_plus_actions_lights_fan.yaml` for rooms with fans).

## Source

- Blueprint: `blueprints/automation/witb_plus_actions_lights_fan/v3/witb_plus_actions_lights.yaml`
- Family v3 README: `blueprints/automation/witb_plus_actions_lights_fan/v3/README_witb_plus_actions_lights_fan_v3.md`
- Package template: `blueprints/automation/witb_plus_actions_lights_fan/v3/witb_plus_actions_lights_fan_package_template.yaml`
- Changelog: `blueprints/automation/witb_plus_actions_lights_fan/v3/CHANGELOG_witb_plus_actions_lights_fan.md`

## Min HA Version

`2026.3.0`

## Inputs

| Section | Input | Type / Default | Purpose |
|---|---|---|---|
| `core` | `occupied_effective` | `entity` (`binary_sensor`), required | Room WITB+ effective occupancy (`binary_sensor.example_room_occupied_effective`) |
| `core` | `automation_override` | `entity` (`input_boolean`), `""` | When ON, blocks all automation actions |
| `core` | `blocking_entities` | `entity` (`input_boolean`, multiple), `[]` | Any ON blocks vacancy OFF actions |
| `core` | `startup_cleanup`, `startup_cleanup_delay` | `boolean` (`true`), `duration` (`00:00:15`) | Cleans up stale auto-tagged lights after HA restart |
| `core` | `on_debounce`, `cooldown_timer`, `cooldown_duration` | `duration` (`00:00:00`), `timer` (`""`), `duration` (`00:00:30`) | Debounce and cooldown protection on ON actions |
| `lights` | `lights`, `auto_tag_lights` | `light` (multiple, `[]`), `input_boolean` (`""`) | Target lights and ownership tag helper |
| `lights` | `light_gating_entity`, `bed_occupied`, `suppress_lights_on_when_in_bed` | `binary_sensor` (`""`), `binary_sensor` (`""`), `boolean` (`true`) | Lux/darkness gate and in-bed suppression |
| `lights` | `lights_on_script`, `lights_off_script` | `script` (`""`) | Optional hook scripts for ON/OFF actions |
| `lights` | `transition_on`, `transition_on_night`, `transition_off` | `number` (`1`, `3`, `2`) | Transition seconds for day ON, night ON, and OFF |
| `lights` | `lights_soft_off_enabled`, `soft_off_timer` | `boolean` (`false`), `timer` (`""`) | 10% dim warning before full OFF |
| `lights` | `lights_claim_if_already_on`, `lights_off_delay` | `boolean` (`true`), `duration` (`00:02:00`) | Claim pre-existing ON lights and vacancy delay before OFF |
| `lights_off_verification` | `lights_off_verify_enabled`, `lights_verify_timer`, `lights_verify_attempts_helper`, `lights_off_verify_delay`, `lights_off_verify_retries`, `lights_off_verify_retry_interval`, `lights_off_keep_tag_on_failure` | `boolean` (`true`), `timer` (`""`), `input_number` (`""`), `duration` (`00:00:05`), `number` (`3`), `duration` (`00:00:05`), `boolean` (`true`) | Event-driven verify/retry after vacancy OFF |
| `night_profile` | `use_night_profile`, `night_start`, `night_end`, `night_start_helper`, `night_end_helper`, `brightness_day_pct`, `brightness_night_pct`, `brightness_day_helper`, `brightness_night_helper` | `boolean` (`true`), `00:00:00`–`06:00:00`, `100%` / `20%`, optional helpers | Day/night brightness and schedule settings |

## Behavior

- **Mode:** `restart` (`max_exceeded: silent`) — all blocking delays are replaced with timers so runs complete immediately and cannot be killed mid-wait.
- **Triggers:** `occupied_on` (`occupied_effective` → `on` for `on_debounce`), `lights_off` (`occupied_effective` → `off` for `lights_off_delay`), `soft_off_done` (`timer.finished` on `soft_off_timer`), `lights_verify_done` (`timer.finished` on `lights_verify_timer`), and `ha_start` (`homeassistant` `start`).
- **Actions:** Evaluates `automation_override` and `blocking_entities`, then dispatches the matching branch to turn lights ON (via `light.turn_on` or `lights_on_script` with hook payload fields), start soft-off or turn OFF (via `light.turn_off` or `lights_off_script`), verify/retry OFF, or clean up stale tags after restart.

## Setup Order

1. Set up WITB+ v4 (or Transit Room v2) for the room and verify `binary_sensor.<slug>_occupied_effective`.
2. Generate and load the room's helper package (`soft_off_timer`, `lights_verify_timer`, `lights_verify_attempts_helper`, `auto_tag_lights`, etc.).
3. Install `blueprints/automation/witb_plus_actions_lights_fan/v3/witb_plus_actions_lights.yaml`.
4. Create an automation from `V3 WITB+ Actions - Lights (3.0.3)` and bind the occupancy sensor, lights, helpers, and optional hook scripts.
