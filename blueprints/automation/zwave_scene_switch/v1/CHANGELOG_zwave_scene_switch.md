# CHANGELOG — Z-Wave Scene Switch

## v1.1.1 — 2026-12-10 — Minimum Home Assistant 2026.12.1 (#56)

- Minimum Home Assistant version raised to 2026.12.1 (`min_version`). No behaviour change.

## v1.1.0

Add Inovelli Red Series 2-1 Dimmer (`VZW31-SN`) support.

- Added `Inovelli` `VZW31-SN` to the `devices` selector filter (`min_version` remains `2024.10.0`; no input key changes).
- Verified `VZW31-SN` against Z-Wave JS `packages/config/config/devices/0x031e/vzw31-sn.json` (`manufacturer: "Inovelli"`, `label: "VZW31-SN"`, parameters `50` `Button Delay Time`, `52` `Smart Bulb Mode`, `123` `Aux Switch Scenes`, no `$if` firmware conditions on parameters 50 or 52; `vzw31-sn.json` does not include a `scenes` map, so Central Scene keys and load ratings were verified from its linked [Inovelli Red Series Dimmer Switch manual](https://help.inovelli.com/en/articles/8194492-red-series-dimmer-switch-manual) — only the Central Scene mapping (`001` = down, `002` = up, `003` = config) matches `LZW30-SN` / `LZW31-SN` under the existing `inovelli` mapping).
- Documented `VZW31-SN` setup notes: keep **Button Delay Time** (parameter 50) non-zero for `x2`–`x5` multi-taps (`0` = **No delay** / **Instant On** disables paddle multi-taps); **Smart Bulb Mode** (parameter 52) is a load-output setting keeping full power on the dimmer output for supported lighting loads (smart bulbs) wired to the dimmer (for scene-only use where a fan or fixture is powered separately from the switch's load output, parameter 52 does not affect it); warned against wiring a fan or other inductive/motor load to the `VZW31-SN`'s load output per the manual; noted that `smart_dimmer` also targets `VZW31-SN` for dimmer and aux-switch use.
- Existing Zooz and `LZW30-SN` / `LZW31-SN` mappings and behaviour are unchanged.

## v1.0.0

Initial release.

- Maps Z-Wave JS Central Scene events (`zwave_js_value_notification`, `command_class: 91`) across Zooz (`ZEN71`, `ZEN71 800LR`, `ZEN72`, `ZEN72 800LR`, `ZEN76`, `ZEN76 800LR`, `ZEN77`, `ZEN77 800LR`) and Inovelli Red (`LZW30-SN`, `LZW31-SN`) switches.
- Normalizes inverted paddle scene numbers at runtime using `device_attr(..., 'manufacturer')` (Zooz `001` = up, `002` = down; Inovelli `002` = up, `001` = down, `003` = config) inside a single template so HA variable re-parsing cannot break zero-padded keys.
- Provides a unified action set across both makes: `up_x1`–`up_x5`, `up_held`, `up_released`, `down_x1`–`down_x5`, `down_held`, `down_released`, and `config_x1` (Inovelli only).
- Uses `mode: queued` (`max: 10`, `max_exceeded: silent`, counting the running run and waiting runs together) so accepted presses execute in order and further presses are dropped silently while all 10 slots are taken.
- Includes `Controls & Gating (optional)` (`automation_override`, `blocking_entities`, `extra_conditions`) with native fail-closed override/blocker checks (`match: any`, unavailable/unknown = OFF, missing entity fails closed) and single evaluation of `extra_conditions` in `actions:`.
