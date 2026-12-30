# Smart Bulb Mode Keeper v1

Keeps one Z-Wave wall switch (Inovelli VZW31-SN or Zooz ZEN71) in smart bulb mode (SBM) without anyone stepping in. Create one automation per switch.

## Files

- `smart_bulb_mode_keeper.yaml` — automation blueprint (`v1.0.0`, min HA `2026.12.1`).
- `CHANGELOG_smart_bulb_mode_keeper.md` — version history.

## What the Blueprint Does

- **Triggers:**
  - `out_of_sbm`: the mode select reads something other than the SBM option (and not `unavailable` / `unknown`) for `out_of_sbm_for_s` (default 120 s). A template trigger, so it fires on the change into that condition, not at startup.
  - `node_alive`: the switch's node status goes `dead` → `alive` and stays `alive` for 10 s (only when a node status sensor is set; `unavailable` → `alive` does not fire).
  - `ha_start`: Home Assistant has started. The run first waits `start_delay_s` (default 480 s) so restart hooks and Z-Wave can settle.
  - `reloaded`: automations were reloaded (`automation_reloaded` event). A reload drops the pending `for:` timer, so the run checks the switch at once. If the select left SBM less than `out_of_sbm_for_s` ago, it first waits out the rest (the template trigger will not fire for a state that was already true) and stops quietly if the switch is no longer out of SBM. After that it follows every gate below: it waits for busy entities and stops quietly if the switch is already in SBM. A reload never sends the optional `notify_service` push (the persistent notification is replaced, not stacked).
  - Every path runs the same checks, so a trigger that finds the switch already in SBM does nothing. A manual Run does the same (no start delay).
- **Model:** read from the select's options. `Enable` is a VZW31-SN (SBM `Enable`); `Local and Z-Wave control disabled` is a ZEN71 (SBM that option). Any other select is reported as unsupported and left alone.
- **Busy entities:** while any `busy_entities` entity is `on`, no write happens. The run waits until all are off (up to `busy_wait_timeout_s`, default 900 s), waits `busy_settle_s` (default 30 s) more, then reads the select again. Checked at the start and again right before every write. Still busy at the timeout: the run stops quietly.
- **Reachability:** if the node reads `dead`, or the switch or select is `unavailable` / `unknown`, and a ping button is set, the run presses it up to `ping_attempts` times (default 2; stops early once the switch answers), waiting `ping_timeout_s` after each press for the entities to answer and the node to leave `dead`. If it is still unreachable there is no write, a notification, and the run stops; the next `alive` trigger tries again. Without a node status sensor the node counts as not dead; the switch and select still must be available.
- **Write:** bulb states are recorded right before the first real write, after the busy wait (`on` stays on; `off`, `unavailable` and `unknown` count as off). If the select reads SBM again after the busy wait, nothing is written and no bulb is touched. The SBM option is written with `select.select_option`, up to `write_attempts` times (default 3), waiting `write_verify_timeout_s` for the select to read it back and `write_retry_s` between attempts. If the select already reads SBM at any check (after the busy wait, after the ping, before a retry), nothing more is written.
- **Bulbs:** after SBM reads back, the run waits up to `bulb_wait_s` for each bulb to leave `unavailable` / `unknown`, then keeps listening for `bulb_boot_grace_s` more (default 10 s, 0 = none) so a bulb that first reports its old state and then reboots into its power-on state is caught. Then it turns on the bulbs that were on and turns off the bulbs that were off (only those that differ), waits `write_verify_timeout_s`, retries once, and reports what is still wrong. The whole bulb phase is bounded by `bulb_wait_s` + `bulb_boot_grace_s` + two `write_verify_timeout_s` waits.
- **Deliberate commands:** during the bulb wait and the grace the run listens for `light` and `homeassistant` `turn_on`, `turn_off` and `toggle` calls. A bulb named in such a call (entity id as a string or list), or every listed bulb when a call names one of `bulb_groups`, is left alone. The run's own calls never count.
- **Notifications:** a persistent notification (`notification_id` per switch) says what failed: not reachable, unsupported model, still out of SBM after the write attempts, or bulbs not restored. A successful run, or one that finds the switch already in SBM, dismisses it. `notify_service` also calls a notify action.
- **Mode:** `single`, `max_exceeded: silent`. A trigger during a run is dropped; the run re-reads the state at its end, and `out_of_sbm` fires again if the switch is still out `out_of_sbm_for_s` later.
- **To keep a switch out of SBM on purpose,** turn the automation off.

## Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `switch_entity` | `entity` (`light`) | required | The switch's light entity |
| `sbm_select` | `entity` (`select`) | required | The switch's smart bulb mode select |
| `node_status` | `entity` (`sensor`) | `[]` | Node status sensor; empty = no `alive` trigger, node counts as not dead |
| `ping_button` | `entity` (`button`) | empty | Ping button; empty = no ping |
| `bulbs` | `entity` (`light`, multiple) | `[]` | Bulbs behind the switch; restored after SBM is back |
| `bulb_groups` | `entity` (`light`, multiple) | `[]` | Group lights; a call naming one counts as deliberate for every listed bulb |
| `busy_entities` | `entity` (multiple) | `[]` | Any `on` blocks writes (for example the restart pre/post scripts) |
| `busy_wait_timeout_s` | `number` (0-7200) | `900` | Longest wait for the busy entities to be off |
| `busy_settle_s` | `number` (0-600) | `30` | Wait after they turn off before the select is read again |
| `out_of_sbm_for_s` | `number` (5-3600) | `120` | How long the select must stay out of SBM before the run starts |
| `start_delay_s` | `number` (0-1800) | `480` | Wait after a Home Assistant start before the first check |
| `write_attempts` | `number` (1-10) | `3` | SBM write attempts |
| `write_retry_s` | `number` (0-120) | `5` | Wait between write attempts |
| `write_verify_timeout_s` | `number` (1-120) | `10` | Wait for the select to read SBM after a write; also the bulb check wait |
| `ping_attempts` | `number` (0-10) | `2` | Ping presses; 0 = no ping |
| `ping_timeout_s` | `number` (1-60) | `8` | Wait after each ping |
| `ping_retry_delay_s` | `number` (0-60) | `1` | Wait between pings |
| `bulb_wait_s` | `number` (0-900) | `120` | Longest wait for each bulb to come back |
| `bulb_boot_grace_s` | `number` (0-120) | `10` | After the bulbs are back, keep listening for deliberate calls this long before comparing with the recorded state |
| `notify_service` | `text` | empty | Notify action to call on a failure, for example `notify.mobile_app_example_phone` |

## Known limits

- A manual change that leaves SBM for `out_of_sbm_for_s` is undone; there is no separate manual-change skip. Turn the automation off to keep a switch out on purpose.
- The `for:` timer and a run in progress are lost on a Home Assistant restart or an automation reload. The start trigger covers a restart and the reload trigger covers a reload (the new run waits out the rest of `out_of_sbm_for_s` if the select left SBM less than that ago). A run cut off after the select write has cut power to the bulbs records them as off in the new run.
- Bulbs that reboot into their own power-on state after the select write are corrected only if they do so within `bulb_boot_grace_s` of coming back (or the check wait); the single retry covers late reports. A bulb that is still `unavailable` after `bulb_wait_s`, or that does not reach its recorded state after the retry, is reported and left as is.
- A group in `bulb_groups` makes every listed bulb deliberate, because the input does not say which group holds which bulb. Use one automation per switch with only its own group.
- A deliberate call that targets only an `area_id`, `device_id` or `label_id` is not seen (only `entity_id`, directly or under `target`, is matched); list the bulb or its group instead.
- Two light calls in the same event-loop tick: only the last is heard (Home Assistant `wait_for_trigger` behaviour). Only `light` and `homeassistant` `turn_on` / `turn_off` / `toggle` are heard; scenes and other services are not.
- Bulbs are recorded after the busy wait, right before the first write, so a state change during a long wait is not undone.
