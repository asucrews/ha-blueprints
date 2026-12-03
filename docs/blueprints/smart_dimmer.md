# Inovelli Smart Dimmer (VZW31-SN)

Implementation documentation for `smart_dimmer.yaml` (`v1.0.0`).

## Source

- Blueprint: `blueprints/automation/smart_dimmer/v1/smart_dimmer.yaml`
- Blueprint README: `blueprints/automation/smart_dimmer/v1/README_smart_dimmer_v1.md`
- Changelog: `blueprints/automation/smart_dimmer/v1/CHANGELOG_smart_dimmer.md`
- Example: `examples/smart_dimmer/living_room_automation.yaml`

## Scope

Maps Z-Wave JS Central Scene events from an Inovelli Smart Dimmer 2-1 Switch (`VZW31-SN`) and an optional wired aux switch to configurable Home Assistant action sequences without requiring helper entities or packages.

- **Does:** Route single press (`1x`), multi-tap (`2x`–`5x`), hold, and release scene events across the up, down, and config buttons on both the main switch and an attached aux switch.
- **Does not:** Manage switch parameters/LED notifications, room occupancy state, or Zigbee/Matter bindings (Z-Wave JS `zwave_js_value_notification` only).

## Min HA Version

`2025.6.0`

## Inputs

| Input Group | Input | Type | Default | Purpose |
|---|---|---|---|---|
| `required_entities` | `inovelli_switch` | `device` (`zwave_js`, Inovelli `VZW31-SN`) | required | Target Z-Wave JS dimmer device |
| `up_actions` | `up_action`, `up_x2_action`, `up_x3_action`, `up_x4_action`, `up_x5_action`, `up_hold_action`, `up_release_action` | `action` | `[]` | Action sequences for main paddle up events |
| `down_actions` | `down_action`, `down_x2_action`, `down_x3_action`, `down_x4_action`, `down_x5_action`, `down_hold_action`, `down_release_action` | `action` | `[]` | Action sequences for main paddle down events |
| `config_actions` | `config_action`, `config_x2_action`, `config_x3_action`, `config_x4_action`, `config_x5_action`, `config_hold_action`, `config_release_action` | `action` | `[]` | Action sequences for main config button events |
| `aux_up_actions` | `aux_up_action`, `aux_up_x2_action`, `aux_up_x3_action`, `aux_up_x4_action`, `aux_up_x5_action`, `aux_up_hold_action`, `aux_up_release_action` | `action` | `[]` | Action sequences for aux paddle up events |
| `aux_down_actons` | `aux_down_action`, `aux_down_x2_action`, `aux_down_x3_action`, `aux_down_x4_action`, `aux_down_x5_action`, `aux_down_hold_action`, `aux_down_release_action` | `action` | `[]` | Action sequences for aux paddle down events |
| `aux_config_action` | `aux_config_action`, `aux_config_x2_action`, `aux_config_x3_action`, `aux_config_x4_action`, `aux_config_x5_action`, `aux_config_hold_action`, `aux_config_release_action` | `action` | `[]` | Action sequences for aux config button events |

## Behavior

- **Mode:** `single` with `max_exceeded: silent`.
- **Trigger:** `zwave_js_value_notification` event filtered by `event_data.device_id: !input inovelli_switch` (`id: Z-Wave Event`).
- **Variables:** Extracts `button` from `trigger.event.data.property_key_name` (`"001"` down, `"002"` up, `"003"` config, `"004"` aux down, `"005"` aux up, `"006"` aux config) and `action_type` from `trigger.event.data.value` (`KeyPressed`, `KeyPressed2x`, `KeyPressed3x`, `KeyPressed4x`, `KeyPressed5x`, `KeyHeldDown`, `KeyReleased`).
- **Actions:** Outer `choose` matches `button`; inner `choose` matches `action_type` and executes the corresponding `!input` sequence. Unconfigured actions default to `[]` (no-op).

## Device Setup Note

Multi-tap scenes (`x2`, `x3`, `x4`, `x5`) do not fire if **Instant On** mode is enabled on the switch. Disable Instant On in the Z-Wave JS device configuration if you plan to use multi-tap actions.

## Setup Order

1. Pair the Inovelli `VZW31-SN` switch via Z-Wave JS and disable Instant On if using `x2`–`x5` multi-taps.
2. Install `blueprints/automation/smart_dimmer/v1/smart_dimmer.yaml`.
3. Create an automation from `Inovelli Smart Dimmer FKA 2-1 Switch - VZW31-SN - ZWave-JS (1.0.0)` and select `inovelli_switch`.
4. Populate the desired button press, hold, or release action sequences.
