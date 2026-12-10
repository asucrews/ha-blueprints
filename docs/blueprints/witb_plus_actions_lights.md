# WITB+ Actions - Lights (v3)

> **Deprecated (v3.0.5):** This lights-only variant is deprecated and gets no further fixes. Use [`witb_plus_actions_lights_fan.yaml`](../../blueprints/automation/witb_plus_actions_lights_fan/v3/witb_plus_actions_lights_fan.yaml) ([v3 README](../../blueprints/automation/witb_plus_actions_lights_fan/v3/README_witb_plus_actions_lights_fan_v3.md)) with fan targets and helpers left empty (`fan_entity`, `fan_switches`, `auto_tag_fan`, fan timers, etc.) and both `fan_turn_on_on_occupy` and `fan_turn_off_on_vacant` set to `false` (setting them to `false` only prevents fan-related startup Config Warnings; see the migration steps below for cooldown and post-migration checks). The file stays at its current path so existing imports continue to work.

Implementation documentation for `witb_plus_actions_lights.yaml` (`v3.0.5`).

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

`2026.12.1`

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

## Migration

New setups should use `witb_plus_actions_lights_fan.yaml` with fan targets and helpers left empty (`fan_entity`, `fan_switches`, `auto_tag_fan`, fan timers, etc.) and both `fan_turn_on_on_occupy` and `fan_turn_off_on_vacant` set to `false` (which only prevents fan-related startup Config Warnings; other startup validation checks still apply). To migrate an existing automation from `V3 WITB+ Actions - Lights [DEPRECATED] (3.0.5)` (`witb_plus_actions_lights.yaml`):

1. Keep your existing WITB+ v4 (or Transit Room v2) occupancy sensor (`binary_sensor.<slug>_occupied_effective`) and helper package (`soft_off_timer`, `lights_verify_timer`, `lights_verify_attempts_helper`, `auto_tag_lights`, etc.).
2. Install `blueprints/automation/witb_plus_actions_lights_fan/v3/witb_plus_actions_lights_fan.yaml` if it is not already installed.
3. Change `use_blueprint.path` in the automation to the installed path of the new blueprint (after a standard GitHub import: `<owner>/witb_plus_actions_lights_fan.yaml`, e.g. `asucrews/witb_plus_actions_lights_fan.yaml`; not a repo folder path).
4. Leave fan targets and helpers empty (`fan_entity`, `fan_switches`, `auto_tag_fan`, fan timers, etc.) and set both `fan_turn_on_on_occupy` and `fan_turn_off_on_vacant` to `false` (both default to `true`; setting them to `false` only prevents fan-related startup Config Warnings).
5. If soft-off (`lights_soft_off_enabled`) or off-verification (`lights_off_verify_enabled`) is used, set `cooldown_timer` and set `cooldown_duration` to at least 6 seconds (otherwise startup validation posts a Config Warning).
6. Keep every other input as it is (same keys and defaults; new optional inputs `manual_off_hold_release` and the on-verify group `lights_on_verification` default to off or the previous behaviour).
7. Review `CHANGELOG_witb_plus_actions_lights_fan.md` from `3.0.8` to `3.7.0` for behaviour changes, especially `3.5.0`, which keeps existing brightness.
8. After migrating, check for a `"WITB+ Actions: Config Warning"` persistent notification after the next Home Assistant restart and fix anything it lists. The config check runs only when Home Assistant starts and only if `startup_cleanup` is on (default); reloading automations does not run it, and if `startup_cleanup` is off, the check never runs.
