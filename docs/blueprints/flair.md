# Smart Vents - Flair

Implementation documentation for `flair.yaml` (`v1.1.2`).

## Scope

Controls Flair smart vents for a single room by translating the upstream WITB+ `occupied_effective` binary sensor into Flair activity status commands (`Active` / `Inactive`) plus clear-hold presses.

- **Does:** Set Flair activity status to `Active` when occupied and `Inactive` after `inactive_delay_minutes` of continuous vacancy; reconcile manual or cloud drift after `reconciliation_delay`; run a 1-minute consistency sweep; sync vent state 30 seconds after Home Assistant startup.
- **Does not:** Compute room occupancy directly (requires WITB+ `binary_sensor.<room_slug>_occupied_effective`, not raw door/motion sensors or the `input_boolean` occupancy helper).

## Source

- Blueprint: `blueprints/automation/flair/v1/flair.yaml`
- Blueprint README: `blueprints/automation/flair/v1/README_flair_v1.md`
- Changelog: `blueprints/automation/flair/v1/CHANGELOG_flair.md`
- Rules: `blueprints/automation/flair/v1/rules_flair.md`
- Use cases: `blueprints/automation/flair/v1/use_cases_flair.md`

## Min HA Version

`2026.12.1`

## Inputs

| Section | Input | Type | Default | Purpose |
|---|---|---|---|---|
| `required_entities` | `occupied_effective` | `entity` (`binary_sensor`) | required | Room WITB+ effective occupancy sensor (`binary_sensor.example_room_occupied_effective`) |
| `required_entities` | `flair_activity_status` | `entity` (`select`) | required | Flair room activity status select entity |
| `required_entities` | `flair_clear_hold` | `entity` (`button`) | required | Flair room clear-hold button entity |
| `optional_settings` | `inactive_delay_minutes` | `number` (`0–60`, min) | `0` | Whole minutes vacant before setting Flair `Inactive` (`0` = immediate) |
| `optional_settings` | `reconciliation_delay` | `number` (`0–60`, s) | `5` | Wait before correcting a mismatched Flair activity status |

## Behavior

- **Mode:** `restart` — latest trigger wins so rapid Flair cloud state changes reset the reconciliation delay without oscillating.
- **Triggers:**
  - `Room Occupied`: `occupied_effective` `off` → `on`.
  - `Room Unoccupied`: `occupied_effective` from `on`/`unavailable`/`unknown` → `off` for `inactive_delay_minutes`.
  - Reconciliation trigger on `flair_activity_status` state changes (ignoring `unknown`/`unavailable`).
  - 1-minute `time_pattern` consistency sweep gated by a top-level condition so runs only start when state is out of step and Flair status has been stable for `reconciliation_delay`.
  - `homeassistant` `start` (waits 30 s, then sets `Active` or `Inactive` based on current `occupied_effective`, ignoring `inactive_delay_minutes`).
- **Actions:** Selects `Active` or `Inactive` on `flair_activity_status` and presses `flair_clear_hold`.

## Setup Order

1. Configure WITB+ v4 for the room and verify `binary_sensor.<room_slug>_occupied_effective`.
2. Install `blueprints/automation/flair/v1/flair.yaml`.
3. Create an automation from `Smart Vents - Flair (1.1.2)` and bind `occupied_effective`, `flair_activity_status`, and `flair_clear_hold`.
4. Optionally set `inactive_delay_minutes` and `reconciliation_delay`.
