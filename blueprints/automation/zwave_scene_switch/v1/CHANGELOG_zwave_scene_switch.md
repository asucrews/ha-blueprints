# CHANGELOG — Z-Wave Scene Switch

## v1.0.0

Initial release.

- Maps Z-Wave JS Central Scene events (`zwave_js_value_notification`, `command_class: 91`) across Zooz (`ZEN71`, `ZEN71 800LR`, `ZEN72`, `ZEN72 800LR`, `ZEN76`, `ZEN76 800LR`, `ZEN77`, `ZEN77 800LR`) and Inovelli Red (`LZW30-SN`, `LZW31-SN`) switches.
- Normalizes inverted paddle scene numbers at runtime using `device_attr(..., 'manufacturer')` (Zooz `001` = up, `002` = down; Inovelli `002` = up, `001` = down, `003` = config) inside a single template so HA variable re-parsing cannot break zero-padded keys.
- Provides a unified action set across both makes: `up_x1`–`up_x5`, `up_held`, `up_released`, `down_x1`–`down_x5`, `down_held`, `down_released`, and `config_x1` (Inovelli only).
- Uses `mode: queued` (`max: 10`, `max_exceeded: silent`, counting the running run and waiting runs together) so accepted presses execute in order and further presses are dropped silently while all 10 slots are taken.
- Includes `Controls & Gating (optional)` (`automation_override`, `blocking_entities`, `extra_conditions`) with native fail-closed override/blocker checks (`match: any`, unavailable/unknown = OFF, missing entity fails closed) and single evaluation of `extra_conditions` in `actions:`.
