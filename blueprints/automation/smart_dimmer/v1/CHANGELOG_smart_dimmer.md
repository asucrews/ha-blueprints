# CHANGELOG — Inovelli Smart Dimmer (VZW31-SN)

## v1.0.0

1.0.0 promoted from legacy, no behaviour change.

- Promoted `smart_dimmer.yaml` from legacy into the active `blueprints/automation/smart_dimmer/v1/` structure with updated `source_url`, `author: asucrews`, and `Version: 1.0.0` description line.
- Listens for `zwave_js_value_notification` events on an Inovelli `VZW31-SN` device (`mode: single`, `max_exceeded: silent`).
- Routes main and aux switch buttons (`001`–`006`: down, up, config, aux down, aux up, aux config) across `KeyPressed`, `KeyPressed2x`–`KeyPressed5x`, `KeyHeldDown`, and `KeyReleased` events to 42 configurable action inputs.
