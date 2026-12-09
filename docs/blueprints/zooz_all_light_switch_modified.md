# Zooz All Light Switch (Modified)

Implementation documentation for `zooz-all.yaml` (`v1.0.0`).

> **Deprecated:** Superseded by [`zwave_scene_switch.md`](./zwave_scene_switch.md) (`zwave_scene_switch.yaml`). Kept for backwards compatibility with existing installations.

## Scope

Maps Z-Wave JS Central Scene button events from Zooz 700/800 Series `ZEN71`, `ZEN72`, `ZEN76`, and `ZEN77` switches and dimmers to user-defined action sequences, with optional WITB+ ON/OFF hook script routing on `1x` paddle presses.

- **Does:** Support multi-device selection, `1x`–`5x` tap and `held` actions on Up (`001` / Button A) and Down (`002` / Button B) paddles, and optional `on_hook_script` / `off_hook_script` overrides for `1x` presses.
- **Does not:** Provide `queued` concurrency (`mode: single`), `Controls & Gating` inputs, `KeyReleased` actions, or Inovelli switch support (use `zwave_scene_switch.yaml` for new setups).

## Source

- Blueprint: `blueprints/automation/zooz_all_light_switch_modified/v1/zooz-all.yaml`
- Blueprint README: `blueprints/automation/zooz_all_light_switch_modified/v1/README_zooz_all_light_switch_modified_v1.md`
- Changelog: `blueprints/automation/zooz_all_light_switch_modified/v1/CHANGELOG_zooz_all_light_switch_modified.md`

## Min HA Version

not declared

## Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `zooz-switch` | `device` (`zwave_js`, Zooz `ZEN71/72/76/77` + `800LR`, multiple) | required | Target Zooz switch/dimmer devices |
| `on_hook_script` | `entity` (`script`) | `[]` | Optional WITB ON hook script; overrides `button_a` on Up 1x |
| `off_hook_script` | `entity` (`script`) | `[]` | Optional WITB OFF hook script; overrides `button_b` on Down 1x |
| `button_a` | `action` | `[]` | Up/On 1x action (ignored if `on_hook_script` is set) |
| `button_a2`–`button_a5` | `action` | `[]` | Up/On 2x–5x actions |
| `button_a_held` | `action` | `[]` | Up/On held action |
| `button_b` | `action` | `[]` | Down/Off 1x action (ignored if `off_hook_script` is set) |
| `button_b2`–`button_b5` | `action` | `[]` | Down/Off 2x–5x actions |
| `button_b_held` | `action` | `[]` | Down/Off held action |

## Behavior

- **Mode:** `single` (`max_exceeded: silent`).
- **Triggers:** `zwave_js_value_notification` events filtered by `device_id` in `zooz-switch`.
- **Actions:** Branches on `property_key_name` (`001` / Up vs `002` / Down) and `value` (`KeyPressed` through `KeyPressed5x`, `KeyHeldDown`). For `1x` presses, calls `on_hook_script` / `off_hook_script` when configured, otherwise runs `button_a` / `button_b`.

## Setup Order

1. For new setups, prefer [`zwave_scene_switch.md`](./zwave_scene_switch.md).
2. For existing setups, install `blueprints/automation/zooz_all_light_switch_modified/v1/zooz-all.yaml`.
3. Select the Zooz switch/dimmer devices in `zooz-switch` and assign `on_hook_script`/`off_hook_script` or button actions.
