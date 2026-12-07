# Z-Wave Scene Switch

Implementation documentation for `zwave_scene_switch.yaml` (`v1.0.0`).

## Source

- Blueprint: `blueprints/automation/zwave_scene_switch/v1/zwave_scene_switch.yaml`
- Blueprint README: `blueprints/automation/zwave_scene_switch/v1/README_zwave_scene_switch_v1.md`
- Changelog: `blueprints/automation/zwave_scene_switch/v1/CHANGELOG_zwave_scene_switch.md`
- Example: `examples/zwave_scene_switch/living_room_automation.yaml`

## Scope

Maps Z-Wave JS Central Scene events (`zwave_js_value_notification`, `command_class: 91`) from one or more Zooz 700/800 Series (`ZEN71`, `ZEN72`, `ZEN76`, `ZEN77`) or Inovelli Red Series (`LZW30-SN`, `LZW31-SN`) switches to a consistent set of Home Assistant action sequences without requiring helper entities or packages.

- **Does:** Normalize manufacturer scene numbering (`001`/`002`/`003`), support multi-device selection, route `1x`–`5x` taps, hold, release, and Inovelli config `1x` press to configured actions in arrival order (`mode: queued`), and enforce optional override, blocking-entity, and extra-condition gating.
- **Does not:** Support Inovelli `VZW31-SN` (covered by `smart_dimmer.yaml`), configure Z-Wave device parameters or LED notifications, or map Zooz `003` remote ZAC99 3-way momentary switch scenes.

## Min HA Version

`2024.10.0` (oldest release supporting every feature used: plural `triggers:`/`conditions:`/`actions:` and `- trigger:` syntax [`2024.10.0`, HA 2024.10 release notes], `- action:` syntax [`2024.8.0`], collapsible input sections with `icon` and `description` [`2024.6.0`, HA blueprint schema docs], `condition` selector [`2023.8.0`, HA 2023.8 release], `device`/`entity` selector `filter:`/`domain:` list syntax [`2023.4.0`, `home-assistant/core#87536`], `if`/`then`/`else`, `stop:`, and `match: any` on state conditions [`2022.5.0`, HA 2022.5 release], and `device_attr()` [`2021.8.0`, HA template docs]).

## Hardware & Scene Numbering Sources

Verified from Z-Wave JS device configuration files (`zwave-js/zwave-js`):

- **Zooz** (`0x027a/zen71.json`, `zen72.json`, `zen76.json`, `zen77.json`; Central Scene labels added in commit `30a4b31c` / PR #9456; 800LR label revisions in commits `c43cbe8f` / PR #6218 and `067b22a2` / PR #7186):
  - Selector models: `ZEN71`, `ZEN71 800LR`, `ZEN72`, `ZEN72 800LR`, `ZEN76`, `ZEN76 800LR`, `ZEN77`, `ZEN77 800LR`.
  - Central Scene keys: `001` (`Upper Paddle`) → `up`, `002` (`Lower Paddle`) → `down`.
- **Inovelli Red** (`0x031e/lzw30-sn.json`, `lzw31-sn.json`; Central Scene labels added in commit `30a4b31c` / PR #9456):
  - Selector models: `LZW30-SN`, `LZW31-SN`.
  - Central Scene keys: `001` (`Down Paddle`) → `down`, `002` (`Up Paddle`) → `up`, `003` (`Config Button`) → `config`.

## Inputs

| Input Group | Input | Type | Default | Purpose |
|---|---|---|---|---|
| `switches` | `devices` | `device` (`zwave_js`, `multiple: true`) | required | One or more Zooz or Inovelli Red switches |
| `up_paddle` | `up_x1`, `up_x2` | `action` | `[]` | Common up-paddle 1x and 2x action sequences |
| `down_paddle` | `down_x1`, `down_x2` | `action` | `[]` | Common down-paddle 1x and 2x action sequences |
| `more_actions` | `up_x3`–`up_x5`, `up_held`, `up_released`, `down_x3`–`down_x5`, `down_held`, `down_released`, `config_x1` | `action` | `[]` | Extended multi-taps, hold/release, and Inovelli config 1x |
| `controls` | `automation_override` | `entity` (`input_boolean`) | `[]` | When ON, ignores all button presses (unavailable/unknown counts as OFF) |
| `controls` | `blocking_entities` | `entity` (`input_boolean` / `binary_sensor`, `multiple: true`) | `[]` | When any is ON, ignores all button presses (unavailable/unknown counts as OFF) |
| `controls` | `extra_conditions` | `condition` | `[]` | Additional conditions evaluated once in `actions:` before acting |

## Behavior

- **Mode:** `queued` (`max: 10`, `max_exceeded: silent`), where `max: 10` counts the running run and waiting runs together: accepted presses run in order, and further presses are dropped silently while all 10 slots are taken.
- **Triggers:** `zwave_js_value_notification` with `event_data: command_class: 91` (`id: scene_event`). Non-Central-Scene events do not trigger.
- **Variables:** Normalizes `devices` to a list of trimmed strings; computes `event_is_configured_device`; resolves `paddle` (`up`, `down`, `config`, `unknown_key`, `unknown_manufacturer`, or `untriggered`) by reading `device_attr(device_id, 'manufacturer')` and `property_key` (falling back to `property_key_name`) inside a single template so HA variable re-parsing cannot turn `"001"` into `1` and break matching; and maps `trigger.event.data.value` to `press_type` (`x1`–`x5`, `held`, `released`, `unmapped`, or `untriggered`).
- **Conditions:** Checks `event_is_configured_device` first (so events from unrelated devices stop silently before entering `actions:` without stop spam), then checks `automation_override` and `blocking_entities` using native `not` + `condition: state` (`match: any`, `state: "on"`).
- **Actions:**
  1. Re-checks `automation_override` and `blocking_entities` natively (`if` ... `else: stop`, failing closed if active or if a configured entity is missing), then evaluates `extra_conditions` once (`if` ... `else: stop`).
  2. Requires `trigger: scene_event` and `event_is_configured_device` (manual UI runs fall through to `default: stop`).
  3. Stops with a reason if `paddle` is `unknown_manufacturer` or `unknown_key`.
  4. Dispatches `up`, `down`, or `config` to the matching `press_type` action input. Unconfigured inputs (`[]`), `KeyReleased` with no configured release action, and unmapped scene values finish silently with no stop spam.

## Device Setup Note

- **Zooz:** Enable Scene Control in Z-Wave JS device parameters if multi-taps (`2x`–`5x`) are not firing.
- **Inovelli Red:** On firmware that exposes parameter 51, disable **Instant On** on `LZW30-SN` (`firmwareVersion >= 1.19`) and enable **Button Delay** on `LZW31-SN` (`firmwareVersion >= 1.47`) for `2x`–`5x` multi-taps.

## Setup Order

1. Pair the Zooz or Inovelli switch via Z-Wave JS and configure multi-tap parameters if using `2x`–`5x` scenes (Zooz: enable Scene Control; Inovelli parameter 51 where exposed: disable **Instant On** on `LZW30-SN` or enable **Button Delay** on `LZW31-SN`).
2. Install `blueprints/automation/zwave_scene_switch/v1/zwave_scene_switch.yaml`.
3. Create an automation from `Z-Wave Scene Switch (1.0.0)` and select the target switch(es) under `devices`.
4. Configure desired paddle/config actions and optional **Controls & Gating (optional)**.
