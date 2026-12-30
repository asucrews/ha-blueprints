# Smart Bulb Mode Keeper

Implementation documentation for `smart_bulb_mode_keeper.yaml` (`v1.0.0`).

## Source

- Blueprint: `blueprints/automation/smart_bulb_mode_keeper/v1/smart_bulb_mode_keeper.yaml`
- Blueprint README: `blueprints/automation/smart_bulb_mode_keeper/v1/README_smart_bulb_mode_keeper_v1.md`
- Changelog: `blueprints/automation/smart_bulb_mode_keeper/v1/CHANGELOG_smart_bulb_mode_keeper.md`
- Runtime test: `tests/smart_bulb_mode_keeper_runtime.py`
- Example: `examples/smart_bulb_mode_keeper/example_smart_bulb_mode_keeper_automation.yaml`

## Scope

Keeps one Z-Wave wall switch (Inovelli VZW31-SN or Zooz ZEN71) in smart bulb mode (SBM). One automation instance per switch.

- **Does:** when the switch's mode select stays out of SBM, writes the SBM option back through `select.select_option` (read back, retried), then puts each listed bulb back in the on/off state recorded before the write. Waits for busy entities (restart scripts), pings a dead node or unavailable switch, leaves bulbs that someone commanded on purpose alone, and reports failures in a per-switch persistent notification (optionally also a notify action).
- **Does not:** write `zwave_js` config parameters, touch `dimmer_mode`, restore brightness or colour (a bulb comes back in its own power-on state; only on/off is corrected), or keep a switch out of SBM on purpose (turn the automation off for that).

## Min HA Version

`2026.12.1`.

## Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `switch_entity` | `entity` (`light`) | required | The switch's light entity |
| `sbm_select` | `entity` (`select`) | required | Smart bulb mode select; the model is read from its options |
| `node_status` | `entity` (`sensor`) | `[]` | Node status sensor for the `dead` → `alive` trigger and the dead-node stop |
| `ping_button` | `entity` (`button`) | empty | Ping button pressed when the node is dead or the switch unreachable |
| `bulbs` | `entity` (`light`, multiple) | `[]` | Bulbs behind the switch |
| `bulb_groups` | `entity` (`light`, multiple) | `[]` | Group lights whose calls count as deliberate for the listed bulbs |
| `busy_entities` | `entity` (multiple) | `[]` | Any `on` pauses writes |
| `busy_wait_timeout_s` | `number` | `900` | Longest wait for the busy entities |
| `busy_settle_s` | `number` | `30` | Settle after they turn off |
| `out_of_sbm_for_s` | `number` | `120` | Time out of SBM before a run starts |
| `start_delay_s` | `number` | `480` | Wait after a Home Assistant start |
| `write_attempts` | `number` | `3` | SBM write attempts |
| `write_retry_s` | `number` | `5` | Wait between writes |
| `write_verify_timeout_s` | `number` | `10` | Read-back wait after a write and after bulb commands |
| `ping_attempts` / `ping_timeout_s` / `ping_retry_delay_s` | `number` | `2` / `8` / `1` | Ping block (same shape as the WITB VZW31-SN on-hook) |
| `bulb_wait_s` | `number` | `120` | Longest wait for each bulb to come back |
| `bulb_boot_grace_s` | `number` | `10` | Grace after the bulbs are back: keep listening for deliberate calls before comparing with the recorded state (0 = none) |
| `notify_service` | `text` | empty | Notify action called on a failure |

## Behavior

- **Mode:** `single`, `max_exceeded: silent`. A trigger during a run is dropped; the run re-reads the state at its end and `out_of_sbm` fires again if the switch is still out later.
- **Triggers:** `out_of_sbm` (template, `for: out_of_sbm_for_s`, inputs through `trigger_variables`), `node_alive` (state `dead` → `alive`, `for: 10 s`, enabled only when a node sensor is set), `ha_start` (`homeassistant` start; the run waits `start_delay_s` first), `reloaded` (`automation_reloaded` event; if the select left SBM less than `out_of_sbm_for_s` ago it waits out the remainder and re-checks, then the same gates as every other trigger; no `notify_service` push on a reload).
- **Flow:** start delay (start trigger only) → busy gate → model from the select options → already in SBM? (dismiss, stop) → ping block when the node is dead or the entities are down → still unreachable? (notify, stop) → unsupported model? (notify, stop) → write loop (busy gate and select re-read before every write; bulbs recorded right before the first real write) → nothing written and already in SBM? (dismiss, stop) → still out? (notify, stop) → bulb wait and boot grace with deliberate-call listening → turn on / turn off the bulbs that differ → check, one retry → notify the leftovers, or dismiss.
- **Busy gate:** waits for every `busy_entities` entity to be off (timeout `busy_wait_timeout_s`), waits `busy_settle_s`, and loops if one came back on. Still busy at the timeout: stops quietly (no notification).
- **Deliberate calls:** `wait_for_trigger` on `call_service` events for `light` and `homeassistant` `turn_on` / `turn_off` / `toggle`, with a state trigger on the bulbs so the wait wakes when one returns. `service_data.entity_id` (or `target.entity_id`) as a string or list; a listed group in the call makes every listed bulb deliberate.
- **Known limit:** a deliberate call that targets only `area_id`, `device_id` or `label_id` is not seen; only `entity_id` (directly or under `target`) is matched.
- **Restarts:** the `for:` timer and a run in progress are lost on a Home Assistant restart or an automation reload; the start trigger covers a restart and the reload trigger covers a reload (a run cut off by a reload starts again from the current state; bulbs the select write already cut power to count as off).

## Setup Order

1. Install `blueprints/automation/smart_bulb_mode_keeper/v1/smart_bulb_mode_keeper.yaml`.
2. Create an automation from `Smart Bulb Mode Keeper (1.0.0)` per switch and fill in the switch, its SBM select and (optionally) the node status sensor, ping button, bulbs and their group.
3. If restart scripts change the switch's SBM, list them in `busy_entities`.
4. Test by setting the select out of SBM from the device page (with the owner's OK): after `out_of_sbm_for_s` it returns and the bulbs go back. Read the trace.
