# Z-Wave Scene Switch v1

Central Scene automation blueprint for Zooz 700/800 Series (`ZEN71`, `ZEN72`, `ZEN76`, `ZEN77`) and Inovelli Red Series (`LZW30-SN`, `LZW31-SN`, `VZW31-SN`) switches over Z-Wave JS (`zwave_js_value_notification`, `command_class: 91`). Supports one or more switches per automation with a unified up/down/config action model, queued concurrency, and optional override, blocking-entity, and extra-condition gating. No helper entities or packages are required.

## Files

- `zwave_scene_switch.yaml` — automation blueprint (`v1.1.1`).
- `CHANGELOG_zwave_scene_switch.md` — version history.

## What the Blueprint Does

- **Trigger:** Listens for `zwave_js_value_notification` events with `event_data: command_class: 91` (Central Scene, `id: scene_event`). Runs in `mode: queued` (`max: 10`, `max_exceeded: silent`, counting the running run and waiting runs together): accepted presses run in order, and further presses are dropped silently while all 10 slots are taken.
- **Device & Gating Conditions:** Top-level `conditions:` filters `trigger.event.data.device_id` against `devices` (unrelated devices stop silently before entering `actions:`) and enforces `automation_override` and `blocking_entities` via native `not` + `state` (`match: any`) guards (`[]` passes; unavailable/unknown counts as OFF).
- **Manufacturer-Aware Scene Mapping:** Reads `device_attr(device_id, 'manufacturer')` at runtime and normalizes `property_key` (falling back to `property_key_name`) inside a single template so Home Assistant variable re-parsing cannot break zero-padded strings (`"001"` / `1`):
  - **Zooz:** `"001"` = Up paddle, `"002"` = Down paddle.
  - **Inovelli:** `"002"` = Up paddle, `"001"` = Down paddle, `"003"` = Config button.
  - Unknown manufacturers or unmapped `property_key` values stop with an explicit reason in the trace.
- **Press Values:** Maps `KeyPressed` (`x1`), `KeyPressed2x`–`KeyPressed5x` (`x2`–`x5`), `KeyHeldDown` (`held`), and `KeyReleased` (`released`) on Up/Down paddles, and `KeyPressed` (`x1`) on Inovelli Config. Unconfigured action inputs default to `[]`, and `KeyReleased` / unmapped scene values finish silently without stop spam.
- **Controls & Manual Runs:** `actions:` re-checks `automation_override` and `blocking_entities` (fail-closed if active or missing) and evaluates `extra_conditions` once so manual UI runs (`automation.trigger` / UI Run) are also gated and stop cleanly with no device action.

## Hardware & Scene Numbering Sources

Verified against the Z-Wave JS device configuration database (`zwave-js/zwave-js`):

- **Zooz** (`packages/config/config/devices/0x027a/zen71.json`, `zen72.json`, `zen76.json`, `zen77.json`; Central Scene labels in commit `30a4b31c` / PR #9456; 800LR label history in commits `c43cbe8f` / PR #6218 and `067b22a2` / PR #7186):
  - Models: `ZEN71`, `ZEN71 800LR`, `ZEN72`, `ZEN72 800LR`, `ZEN76`, `ZEN76 800LR`, `ZEN77`, `ZEN77 800LR`.
  - Scenes: `"1"` (`"001"`) = `Upper Paddle`, `"2"` (`"002"`) = `Lower Paddle`. (ZEN71/ZEN72 also define `"3"` = `Remote Switch` for a ZAC99 momentary 3-way switch when enabled; not mapped here.)
- **Inovelli:**
  - `LZW30-SN`, `LZW31-SN` (`packages/config/config/devices/0x031e/lzw30-sn.json`, `lzw31-sn.json`; Central Scene labels in commit `30a4b31c` / PR #9456):
    - Scenes: `"1"` (`"001"`) = `Down Paddle`, `"2"` (`"002"`) = `Up Paddle`, `"3"` (`"003"`) = `Config Button`.
  - `VZW31-SN` (Red Series 2-1 Dimmer; `packages/config/config/devices/0x031e/vzw31-sn.json`, which defines `"manufacturer": "Inovelli"`, `"label": "VZW31-SN"`, parameters `50` `Button Delay Time`, `52` `Smart Bulb Mode`, and `123` `Aux Switch Scenes`, with no `scenes` block and no `$if` firmware conditions on parameters `50` or `52`; Central Scene keys and load ratings verified from its linked [Inovelli Red Series Dimmer Switch manual](https://help.inovelli.com/en/articles/8194492-red-series-dimmer-switch-manual)):
    - Scenes: `"001"` = `Down Paddle`, `"002"` = `Up Paddle`, `"003"` = `Config Button`. (Aux-switch scenes `"004"`–`"006"` when parameter 123 is enabled are not mapped here.)

## Device Setup Note

- **Zooz:** Ensure Scene Control is enabled in Z-Wave JS device parameters so multi-tap (`2x`–`5x`) events are reported.
- **Inovelli Red (`LZW30-SN` / `LZW31-SN`):** On firmware that exposes parameter 51, `2x`–`5x` multi-tap scenes require **Instant On** disabled on `LZW30-SN` (`firmwareVersion >= 1.19`) and **Button Delay** enabled on `LZW31-SN` (`firmwareVersion >= 1.47`).
- **Inovelli `VZW31-SN`:**
  - **Button Delay Time** (parameter 50) must be non-zero (`3`–`9` for `300 ms`–`900 ms`, default `5` / `500 ms`) for `2x`–`5x` multi-tap scenes; setting `0` (**No delay**, called **Instant On** in Inovelli docs) disables paddle multi-tap detection.
  - **Smart Bulb Mode** (parameter 52) is a load-output setting that keeps the dimmer's output at full power for supported lighting loads (smart bulbs) wired to the dimmer, not a scene requirement:
    - For scene-only use where a fan or fixture is powered separately from the switch's load output, parameter 52 does not affect it.
    - If the switch's load output powers smart bulbs, keep **Smart Bulb Mode** (parameter 52) enabled so the load output stays at full power.
  - **Load-output limit:** Do not wire a fan or other inductive/motor load to the `VZW31-SN`'s load output — Inovelli explicitly excludes fans and inductive loads from the `VZW31-SN`'s ratings ([VZW31-SN manual](https://help.inovelli.com/en/articles/8194492-red-series-dimmer-switch-manual)).
  - Note: [`smart_dimmer`](../../smart_dimmer/v1/README_smart_dimmer_v1.md) also targets the `VZW31-SN` for dimmer use (and supports aux-switch scenes `004`–`006`).

## Key Inputs

| Input Group | Inputs | Type | Default | Purpose |
|---|---|---|---|---|
| `switches` | `devices` | `device` (`zwave_js`, `multiple: true`, Zooz ZEN71/72/76/77 + 800LR, Inovelli LZW30-SN/LZW31-SN/VZW31-SN) | required | Switches that trigger this automation |
| `up_paddle` | `up_x1`, `up_x2` | `action` | `[]` | Common up-paddle 1x and 2x actions |
| `down_paddle` | `down_x1`, `down_x2` | `action` | `[]` | Common down-paddle 1x and 2x actions |
| `more_actions` | `up_x3`–`up_x5`, `up_held`, `up_released`, `down_x3`–`down_x5`, `down_held`, `down_released`, `config_x1` | `action` | `[]` | Additional multi-taps, hold/release, and Inovelli config 1x |
| `controls` | `automation_override`, `blocking_entities`, `extra_conditions` | `input_boolean`, `input_boolean`/`binary_sensor` (`multiple`), `condition` | `[]` | Optional override, blocking entities, and extra conditions |

## Setup

1. Pair the Zooz or Inovelli switch via Z-Wave JS and configure multi-tap / load-output parameters as needed (Zooz: enable Scene Control; `LZW30-SN`/`LZW31-SN` parameter 51 where exposed: disable **Instant On** on `LZW30-SN` or enable **Button Delay** on `LZW31-SN`; `VZW31-SN`: keep **Button Delay Time** parameter 50 non-zero — `0` = **No delay** / **Instant On** disables `2x`–`5x` multi-taps — and if smart bulbs are wired to the dimmer's load output, enable **Smart Bulb Mode** parameter 52; for scene-only use where a fan or fixture is powered separately from the switch's load output, parameter 52 does not affect it, and do not wire a fan or other inductive/motor load to the `VZW31-SN`'s load output per the [VZW31-SN manual](https://help.inovelli.com/en/articles/8194492-red-series-dimmer-switch-manual)).
2. Create an automation from `Z-Wave Scene Switch (1.1.1)` in the Home Assistant UI (or YAML).
3. Select one or more switches under **Switches**, then configure **Up paddle**, **Down paddle**, and any **More presses / hold / config (optional)** actions.
4. Optionally configure `automation_override`, `blocking_entities`, or `extra_conditions` under **Controls & Gating (optional)**.

## Standards Notes

- **Restart/reload recovery (`STANDARDS.md` §6):** Not applicable. This blueprint is a stateless event mapper with no `for:` timers, waits, delays, or target state to reconcile across restarts or reloads.
- **No-op skip (`STANDARDS.md` §6):** Not applicable. Each run forwards a deliberate physical button press directly to user-defined action sequences.
- **"Respect other automations" (`STANDARDS.md` §3):** Not applicable. Physical button presses intentionally dispatch user-configured actions rather than maintaining automated device state.
