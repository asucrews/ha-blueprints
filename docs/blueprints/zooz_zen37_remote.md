# Zooz ZEN37 Wall Remote

Implementation documentation for `zooz_zen37_remote.yaml` (`v1.0.1`).

## Source

- Blueprint: `blueprints/automation/zooz_zen37_remote/v1/zooz_zen37_remote.yaml`
- Blueprint README: `blueprints/automation/zooz_zen37_remote/v1/README_zooz_zen37_remote_v1.md`
- Changelog: `blueprints/automation/zooz_zen37_remote/v1/CHANGELOG_zooz_zen37_remote.md`
- Example: `examples/zooz_zen37_remote/living_room_automation.yaml`

## Scope

Maps Z-Wave JS Central Scene events (`zwave_js_value_notification`, `command_class: 91`) from a Zooz ZEN37 800LR 4-button wall remote to configurable Home Assistant action sequences without requiring helper entities or packages.

- **Does:** Filter Central Scene events to the configured `remote` device, normalize `property_key` (`"001"`–`"004"`, with `property_key_name` fallback) and `value` (`KeyPressed`, `KeyPressed2x`–`KeyPressed5x`, `KeyHeldDown`, `KeyReleased`) across 28 action inputs (`1x`–`5x`, hold, release per button), run accepted presses in order (`mode: queued`, `max: 10`, `max_exceeded: silent`), stop with a reason on unknown scenes/values or manual UI runs, and enforce fail-closed override, blocking-entity, and extra-condition gating.
- **Does not:** Configure Z-Wave device parameters, read entity states in templates, or impose `respect_others` / restart-recovery logic (each run mirrors a physical button press).

## Min HA Version

`2026.12.1` (the release the author runs and tests on; the features used need at least `2024.10.0`: plural `triggers:`/`conditions:`/`actions:` and `- trigger:` syntax [`2024.10.0`, HA 2024.10 release notes], collapsible input sections with `icon` and `description` [`2024.6.0`, HA 2024.6 release notes / blueprint schema docs], `condition` selector [`2023.8.0`, HA 2023.8 release notes], `device`/`entity` selector `filter:` list syntax [`2023.4.0`, `home-assistant/core#87536`], `if`/`then`/`else`, `stop:`, and `match: any` on state conditions [`2022.5.0`, HA 2022.5 release notes], `action` selector [`2021.3.0`, HA 2021.3 release notes], `variables:` [`0.115.0`, HA 0.115 release notes], and `mode: queued`, `choose:`, and `not` conditions [`0.113.0`, HA 0.113 release notes]).

## Hardware & Scene Numbering Sources

Verified from Z-Wave JS (`zwave-js/zwave-js`, `packages/config/config/devices/0x027a/zen37.json`; commits `11645ce5` / PR #6577, `41f9af0b` / PR #9180, and `30a4b31c` / PR #9456):

- **Selector models:** `ZEN37 800LR` (official Z-Wave JS label) and `ZEN37 LR` (legacy custom-config label), manufacturer `Zooz`, integration `zwave_js`.
- **Central Scene keys:** `"001"` = `Button 1`, `"002"` = `Button 2`, `"003"` = `Button 3`, `"004"` = `Button 4`.
- **Parameter 10 (`firmwareVersion >= 2.40`):** `Scene Control Multi-Tap` (`0` enabled by default; disabling limits Central Scene reporting to single taps).

## Inputs

| Input Group | Input | Type | Default | Purpose |
|---|---|---|---|---|
| `remote` | `remote` | `device` (`zwave_js`, Zooz `ZEN37 800LR` / `ZEN37 LR`, `multiple: false`) | required | ZEN37 remote device to listen for Central Scene events on |
| `button_1`–`button_4` | `button_<1..4>_x1`–`x5`, `button_<1..4>_held`, `button_<1..4>_released` | `action` | `[]` | Action sequences for Buttons 1–4 (`1x`–`5x` tap, hold, release) |
| `controls` | `automation_override` | `entity` (`input_boolean`, `multiple: false`) | `[]` | When ON, unavailable, unknown, or missing, ignores all button presses |
| `controls` | `blocking_entities` | `entity` (`input_boolean` / `binary_sensor`, `multiple: true`) | `[]` | When any is ON, unavailable, unknown, or missing, ignores all button presses |
| `controls` | `extra_conditions` | `condition` | `[]` | Additional conditions evaluated once in `actions:` before acting |

## Behavior

- **Mode:** `queued` (`max: 10`, `max_exceeded: silent`), where `max: 10` counts the running run and waiting runs together: accepted presses run in order, non-blocking calls such as `script.turn_on` drain the queue fast, and further presses (or repeated `KeyHeldDown` events on firmware that emits them) are dropped silently while all 10 slots are taken.
- **Triggers:** `zwave_js_value_notification` (`id: scene_event`) with `event_data` filtering `device_id` (`remote`) and `command_class: 91`.
- **Variables:** Maps `property_key` (falling back to `property_key_name`) to `button` (`button_1`–`button_4`, `unknown_scene`, or `untriggered`) and `value` to `press_type` (`x1`–`x5`, `held`, `released`, `unknown_value`, or `untriggered`), each inside a single template so HA variable re-parsing cannot break zero-padded strings like `"001"`.
- **Conditions:** Checks `automation_override` and `blocking_entities` using native `not` wrapping `condition: state` (`match: any`, `state: ["on", unknown, unavailable]`), so `[]` passes while `"on"`, `unknown`, `unavailable`, or missing configured entities fail closed.
- **Actions:**
  1. Re-evaluates `automation_override` and `blocking_entities` natively (`if` ... `else: stop`, failing closed on `"on"`, `unknown`, `unavailable`, or missing entities), then evaluates `extra_conditions` once (`if` ... `else: stop`).
  2. Requires `trigger: scene_event` (manual UI runs fall through to `default: stop`).
  3. Stops with a reason if `button == 'unknown_scene'` or `press_type == 'unknown_value'`.
  4. Dispatches `button_1`–`button_4` × `x1`–`x5` / `held` / `released` to the matching action sequence input; unconfigured inputs (`[]`) finish cleanly as a no-op.

## Setup Order

1. Pair the Zooz ZEN37 800LR remote via Z-Wave JS (and on firmware `>= 2.40`, keep parameter 10 **Scene Control Multi-Tap** enabled if using `2x`–`5x` actions).
2. Install `blueprints/automation/zooz_zen37_remote/v1/zooz_zen37_remote.yaml`.
3. Create an automation from `Zooz ZEN37 Wall Remote (1.0.1)` and select the remote under `remote`.
4. Configure desired button actions and optional **Controls & Gating (optional)**.
