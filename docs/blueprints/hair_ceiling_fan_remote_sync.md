# HAIR Ceiling Fan Remote Sync

Implementation documentation for `hair_ceiling_fan_remote_sync.yaml` (`v1.1.0`).

## Source

- Blueprint: `blueprints/automation/hair_ceiling_fan_remote_sync/v1/hair_ceiling_fan_remote_sync.yaml`
- Blueprint README: `blueprints/automation/hair_ceiling_fan_remote_sync/v1/README_hair_ceiling_fan_remote_sync_v1.md`
- Changelog: `blueprints/automation/hair_ceiling_fan_remote_sync/v1/CHANGELOG_hair_ceiling_fan_remote_sync.md`
- Examples: `examples/hair_ceiling_fan_remote_sync/living_room_automation.yaml`, `examples/hair_ceiling_fan_remote_sync/per_speed_automation.yaml`
- Runtime test: `tests/hair_ceiling_fan_remote_sync_runtime.py`

## Scope

Keeps Home Assistant ceiling fan and optional fan-light helper entities synchronized when a physical handheld RF remote is pressed and received by HAIR (`event` entities).

- **Does:** Listen for HAIR `single_press` events on the fan button events (power and direction accept several events each; optional light button event) and update the corresponding `input_boolean`, `input_number`, and `input_select` helpers.
- **Does not:** Transmit RF commands or drive physical devices directly (see `hair_ceiling_fan_send.yaml` for transmitting).

## Min HA Version

`2026.12.1` (the features used need at least `2024.10.0`: it uses `triggers:` / `conditions:` / `actions:` syntax, trigger `enabled:`, and collapsible input sections).

## Inputs

### Handheld Fan Events

| Input | Type | Default | Purpose |
|---|---|---|---|
| `fan_power_event` | `entity` (`event`), multiple | required | Handheld remote fan power button event(s); list every per-speed power event for remotes with a code per speed |
| `fan_speed_1_event`..`fan_speed_6_event` | `entity` (`event`) | required | Handheld remote speed 1–6 button events |
| `fan_direction_event` | `entity` (`event`), multiple | required | Handheld remote fan direction button event(s); list every per-speed direction event for remotes with a code per speed |

### Fan State Helpers

| Input | Type | Default | Purpose |
|---|---|---|---|
| `fan_state_helper` | `entity` (`input_boolean`) | required | Fan power state helper |
| `fan_speed_percentage_helper` | `entity` (`input_number`) | required | Fan speed percentage helper (`0`–`100`) |
| `fan_speed_preset_helper` | `entity` (`input_select`) | required | Fan speed preset helper (`"1"`–`"6"`) |
| `fan_direction_helper` | `entity` (`input_select`) | required | Fan direction helper (`forward` / `reverse`) |

### Light Sync (optional)

| Input | Type | Default | Purpose |
|---|---|---|---|
| `light_power_event` | `entity` (`event`) | `[]` | Optional handheld remote light power button event |
| `light_brightness_helper` | `entity` (`input_number`) | `""` | Optional fan light brightness helper toggled between `0` and `100` |

## Behavior

- **Mode:** `queued` (`max: 20`, `max_exceeded: silent`) so rapid handheld presses are processed sequentially without dropping events.
- **Triggers:** State triggers for each button event with `not_from: unavailable` and `not_to: [unavailable, unknown]`. The `light_power` trigger uses `enabled:` so it stays inactive when `light_power_event` is left empty (`[]`).
- **Condition:** Rejects attribute-only updates (`from_state.state == to_state.state`), `unavailable`/`unknown` transitions, manual UI runs, and any event where `event_type != 'single_press'`.
- **Actions:**
  - `fan_power` (any listed power event): toggles `fan_state_helper` if `has_value()`. Never sets speed, preset, or percentage.
  - `fan_speed_1`..`fan_speed_6`: turns on `fan_state_helper`, sets `fan_speed_percentage_helper` to `(speed * 100 / 6) | int`, and sets `fan_speed_preset_helper` to `speed | string`.
  - `fan_direction` (any listed direction event): toggles `fan_direction_helper` between `forward` and `reverse` when currently one of those values. Never sets speed.
  - `light_power`: sets `light_brightness_helper` to `0` if `> 0`, else `100` (when configured, `has_value()`, and `is_number()`).

## Setup Order

1. Install `blueprints/automation/hair_ceiling_fan_remote_sync/v1/hair_ceiling_fan_remote_sync.yaml` into Home Assistant (`blueprints/automation/<namespace>/hair_ceiling_fan_remote_sync.yaml`).
2. Create an automation from `HAIR Ceiling Fan Remote Sync (1.1.0)` and bind the fan `event` entities (one per speed button, one or several each for power and direction) and 4 fan helpers.
3. Optionally bind `light_power_event` and `light_brightness_helper` if the fan has a synced light.
