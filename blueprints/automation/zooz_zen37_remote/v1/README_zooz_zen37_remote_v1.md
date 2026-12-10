# Zooz ZEN37 Wall Remote v1

Central Scene automation blueprint (`v1.0.1`) for the Zooz ZEN37 800LR 4-button wall remote over Z-Wave JS (`zwave_js_value_notification`, `command_class: 91`). Maps Buttons 1–4 across `1x`–`5x` tap, `held`, and `released` events (28 action inputs) with queued concurrency and optional override, blocking-entity, and extra-condition gating. No helper entities or packages are required.

## Files

- `zooz_zen37_remote.yaml` — automation blueprint (`v1.0.1`).
- `CHANGELOG_zooz_zen37_remote.md` — version history.

## What the Blueprint Does

- **Trigger:** Listens for `zwave_js_value_notification` events filtered by `device_id` (`remote`) and `command_class: 91` (Central Scene, `id: scene_event`). Runs in `mode: queued` (`max: 10`, `max_exceeded: silent`, counting the running run and waiting runs together): accepted presses run in order, non-blocking calls such as `script.turn_on` drain the queue quickly, and excess presses or repeated `KeyHeldDown` events are dropped silently while all 10 slots are taken.
- **Variables:** Reads `trigger.event.data.property_key` (falling back to `property_key_name`) and `trigger.event.data.value` inside single templates so Home Assistant variable re-parsing cannot turn `"001"` into `1` and break string comparisons:
  - **Scene keys:** `"001"` → `button_1`, `"002"` → `button_2`, `"003"` → `button_3`, `"004"` → `button_4`.
  - **Press values:** `KeyPressed` (`x1`), `KeyPressed2x`–`KeyPressed5x` (`x2`–`x5`), `KeyHeldDown` (`held`), `KeyReleased` (`released`).
- **Controls & Manual Runs:** Top-level `conditions:` and `actions:` enforce `automation_override` and `blocking_entities` natively (`match: any`, `state: ["on", unknown, unavailable]` inside `not`, so `[]` passes while `"on"`, `unknown`, `unavailable`, or missing configured entities fail closed), and `actions:` evaluates `extra_conditions` once before dispatching. A manual Run from the UI skips top-level `conditions:`, evaluates Controls & Gating in `actions:`, and stops cleanly without running any button action.
- **Dispatch & Unknown Payloads:** Branches on `button` × `press_type` via `choose`. Unconfigured action inputs default to `[]` and finish as a no-op; unknown `property_key` or `value` payloads stop cleanly with an explicit reason in the trace without running any action.

## Hardware & Scene Numbering Sources

Verified against the Z-Wave JS device configuration database (`zwave-js/zwave-js`, `packages/config/config/devices/0x027a/zen37.json`; initial addition in commit `11645ce5` / PR #6577, parameter 10 in commit `41f9af0b` / PR #9180, Central Scene labels in commit `30a4b31c` / PR #9456):

- **Manufacturer / Model:** `"Zooz"` (`0x027a`), `"ZEN37 800LR"` (`0x7000:0xf003`). The device selector also includes `"ZEN37 LR"` for compatibility with older custom device configs.
- **Central Scene keys:** `"1"` (`"001"`) = `Button 1`, `"2"` (`"002"`) = `Button 2`, `"3"` (`"003"`) = `Button 3`, `"4"` (`"004"`) = `Button 4`.

## Device Setup Note

- On ZEN37 firmware `>= 2.40`, Z-Wave parameter 10 (**Scene Control Multi-Tap**) defaults to `0` (enabled). Keep it enabled if you use `2x`–`5x` multi-tap actions; disabling it limits reporting to single taps.
- Some firmware sends repeated `KeyHeldDown` events while a button is held; unused `*_held` inputs default to `[]` and `mode: queued` (`max: 10`, `max_exceeded: silent`) drops excess repeats silently.

## Key Inputs

| Input Group | Inputs | Type | Default | Purpose |
|---|---|---|---|---|
| `remote` | `remote` | `device` (`zwave_js`, Zooz `ZEN37 800LR` / `ZEN37 LR`, `multiple: false`) | required | ZEN37 remote device that triggers this automation |
| `button_1`–`button_4` | `button_<1..4>_x1`–`x5`, `button_<1..4>_held`, `button_<1..4>_released` | `action` | `[]` | Action sequences for Buttons 1–4 (`1x`–`5x`, hold, release) |
| `controls` | `automation_override`, `blocking_entities`, `extra_conditions` | `input_boolean`, `input_boolean`/`binary_sensor` (`multiple`), `condition` | `[]` | Optional override, blocking entities, and extra conditions |

## Setup

1. Pair the Zooz ZEN37 800LR remote via Z-Wave JS.
2. Create an automation from `Zooz ZEN37 Wall Remote (1.0.1)` in the Home Assistant UI (or YAML) and select the remote under **Remote**.
3. Configure desired actions under **Button 1 (optional)** through **Button 4 (optional)** (using non-blocking calls such as `script.turn_on` for long-running scripts so the queue stays responsive).
4. Optionally configure `automation_override`, `blocking_entities`, or `extra_conditions` under **Controls & Gating (optional)**.

## Standards Notes

- **Restart/reload recovery (`STANDARDS.md` §6):** Not applicable. This blueprint is a stateless button-event mapper with no `for:` timers, waits, delays, or target state to reconcile across restarts or reloads.
- **No-op skip (`STANDARDS.md` §6):** Not applicable. Each run forwards a deliberate physical button press directly to user-defined action sequences.
- **"Respect other automations" (`STANDARDS.md` §3):** Not applicable. Each run mirrors a physical button press rather than maintaining automated device state.
- **Companion package template (`STANDARDS.md` §7):** None needed; this blueprint requires no helper entities.
- **Minimum Home Assistant version (`2026.12.1`):** The release the author runs and tests on. The features used need at least `2024.10.0`: plural `triggers:`/`conditions:`/`actions:` and `- trigger:` syntax (`2024.10.0`, HA 2024.10 release notes), collapsible input sections with `icon` and `description` (`2024.6.0`, HA 2024.6 release notes / blueprint schema), `condition` selector (`2023.8.0`, HA 2023.8 release notes), `device` and `entity` selector `filter:` list syntax (`2023.4.0`, `home-assistant/core#87536`), `if`/`then`/`else`, `stop:`, and `match: any` on state conditions (`2022.5.0`, HA 2022.5 release notes), `action` selector (`2021.3.0`), `variables:` (`0.115.0`), and `mode: queued`, `choose:`, and `not` conditions (`0.113.0`).
