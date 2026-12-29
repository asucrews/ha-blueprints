# Restart Smart Bulb Mode

Implementation documentation for `restart_smart_bulb_mode.yaml` (`v1.0.3`).

## Source

- Blueprint: `blueprints/script/restart_smart_bulb_mode/v1/restart_smart_bulb_mode.yaml`
- Family README: `blueprints/script/restart_smart_bulb_mode/README.md`
- Version README: `blueprints/script/restart_smart_bulb_mode/v1/README_restart_smart_bulb_mode_v1.md`
- Changelog: `blueprints/script/restart_smart_bulb_mode/v1/CHANGELOG_restart_smart_bulb_mode.md`
- Example: `examples/restart_smart_bulb_mode/restart_smart_bulb_mode_scripts.yaml`
- Runtime test: `tests/restart_smart_bulb_mode_runtime.py`

## Scope

Takes the configured Z-Wave wall switches out of smart bulb mode (SBM) before a restart and puts them back after startup, restoring each bulb's pre-restart on/off state, as the pre-restart and post-startup hooks of the Restart Hooks integration.

- **Does:** Snapshot bulb states into a mask helper, leave/enter SBM through each switch's `select`, park switch power per the pre-restart bulb states, restore bulb states post-startup, and confirm with `{"ok": ..., "failed": [...]}`.
- **Does not:** Touch `dimmer_mode`, `set_config_parameter`, ceiling fan switches, or any bulb whose switch is not configured; implement occupancy or lighting behavior of its own.

## Min HA Version

`2026.12.1` (uses `action:` syntax and collapsible input sections).

## Inputs

### Hook phase

| Input | Type | Default | Purpose |
|---|---|---|---|
| `phase` | `select` (`pre` / `post`) | `pre` | Which half of the restart this instance handles |

### Switches

| Input | Type | Default | Purpose |
|---|---|---|---|
| `switches` | `object` (required) | — | List of `{switch, mode_select, bulbs}` entries in a fixed order (the mask lines up with this order). `switch` is the wall switch, `mode_select` its SBM `select`, `bulbs` the smart bulbs it powers |

### Restart state

| Input | Type | Default | Purpose |
|---|---|---|---|
| `state_helper` | `input_text` | — | Mask helper written by pre before any switch change and cleared by post (max length 255) |

### Timing (optional)

| Input | Type | Default | Purpose |
|---|---|---|---|
| `settle_ms` | `number` (`100–5000`, `ms`) | `1000` | Delay between any two writes to the same switch |
| `pre_budget_seconds` | `number` (`3–15`, `s`) | `8` | Pre only: seconds after the run starts past which no new switch send starts (a started lit switch is always parked on) |
| `bulb_wait_seconds` | `number` (`0–600`, `s`) | `80` | Post only: how long to keep restoring the target bulbs before giving up on the ones still not off |
| `bulb_round_seconds` | `number` (`2–30`, `s`) | `5` | Post only: seconds between active bulb rounds |
| `bulb_boot_grace_seconds` | `number` (`0–120`, `s`) | `8` | Post only: wait after the switches are back in SBM before the first bulb round (skipped when no switch was restored) |
| `bulb_min_window_seconds` | `number` (`0–600`, `s`) | `25` | Post only: minimum seconds to keep commanding the target bulbs, even if they all read off early (capped by `bulb_wait_seconds`) |
| `post_deadline_seconds` | `number` (`0–600`, `s`) | `100` | Post only: seconds after the run starts past which no new bulb round starts |
| `switch_start_delay_seconds` | `number` (`0–300`, `s`) | `0` | Post only: seconds after the run starts before the first switch command is sent |
| `switch_retry_seconds` | `number` (`5–300`, `s`) | `60` | Post only: seconds after the retry phase begins during which a stuck switch (including one skipped in the waves as dead) is pinged and re-sent |
| `switch_retry_interval_seconds` | `number` (`2–120`, `s`) | `10` | Post only: seconds between retry passes, and how long a pinged node gets to come back |
| `restore_stagger_seconds` | `number` (`0–30`, `s`) | `3` | Post only: seconds between switch restore waves |
| `max_bulbs_per_wave` | `number` (`1–25`) | `4` | Post only: at most how many bulbs' worth of switches restore in one wave; every restored switch counts all its bulbs, because restoring the mode can briefly cut power; an over-cap switch restores alone |
| `rerun_window_minutes` | `number` (`0–1440`, `min`) | `15` | Post only: how long after pre a mask stays usable for the no-switch-work path; past it with nothing out of SBM, no bulb work runs |

## Behavior

Pre (`phase: pre`):

1. Writes the mask (`<unix ts>;<one bit per bulb — 0 only when the bulb reads off — grouped per switch, comma separated>`) to `state_helper`. Fails clearly past 255 chars instead of truncating; touches no switch when the helper does not read the mask back (`mask_write_failed`).
2. Handles one switch at a time, in list order, one Z-Wave entity per call: switches whose bulbs were on go first, each done fully (power on if needed, settle, leave SBM, settle, park on), then all-off switches leave SBM one at a time and park off. The budget is checked before every send — a switch that does not fit stays in SBM and is reported, except a started switch, which always gets its settle and park-on (even past the budget) and is reported as failed if the park does not take. A skipped park-off is not a failure, and a never-started lit switch still in SBM is listed in the trace's skipped list rather than failing the run. Settle delays run per switch since that switch's own exit only.
3. Verifies from states: unknown models, VZW31 switches whose `dimmer_mode` is not `On/Off mode`, switches still in SBM, and switches whose power is not as parked land in `failed`.

Post (`phase: post`):

1. Waits (up to 30 s) for the configured mode selects and switches to be available again, then holds until `switch_start_delay_seconds` (default 0 s) after the run started, detects each switch's model from its now-available options, then validates the mask (groups and bits line up with the list, timestamp under 24 h old and not more than 300 s in the future).
2. Restores every known-model switch that is out of SBM and whose Z-Wave node does not read `dead` in waves packed by bulb count: every restored switch counts all its bulbs, because restoring the mode can briefly cut power and reboot bulbs that stayed on. At most `max_bulbs_per_wave` (default 4) bulbs per wave (an over-cap switch restores alone), with `restore_stagger_seconds` (default 3 s) between waves. Inside a wave the switches restore one at a time (turn on, settle, select SBM built from the switches that got power in that wave, re-checking node status and SBM state). The pre-only `dimmer_mode` check does not gate post. Every delay after the first wave's sends listens for light commands instead of sleeping deaf. After the waves it reads every switch back: a switch whose select still does not read its SBM option is stuck (switches whose node reads `dead` are skipped during the waves and handled here, retried only within `switch_retry_seconds`), and each stuck switch is pinged through its device's ping button when the node reads `dead` (waiting, while listening for light commands, until the node leaves `dead` and the select is readable), re-checked against the remaining budget for the calls still needed, and re-sent power (when not already on) then SBM (re-checked after settling and skipped if already in SBM) on the retry interval until it reads SBM, the retry budget runs out, or the remaining time would cut the bulb minimum window. Switches that read SBM are never re-sent.
3. Whenever the mask is valid (under 24 h old, not more than 300 s in the future) and names bulbs to restore, turns off those bulbs: when switches were restored it covers every 0-bit bulb of a fresh mask, but a mask older than `rerun_window_minutes` (default 15 min) is limited to the bulbs of the switches this run actually restored; on the no-switch-work path only a mask from the last `rerun_window_minutes` restores anything — a stale mask on an unrelated later start (crash, power loss) restores nothing. Mask age is clamped at 0, so a zero re-run window disables the no-switch-work bulb window entirely. On the switch-restored path each out-of-SBM switch's own state (read right after the entity wait, before post restores power) is compared with its mask group: an all-0 group on a switch that reads on leaves its bulbs alone, while a group with a 1 bit on a switch that reads off, with one of its bulbs still reading on, turns off every bulb of that switch; otherwise the mask decides. The run's own state changes never count as a wall-paddle signal. Waits a boot grace when switches were restored (default 8 s), then runs active rounds every `bulb_round_seconds` (default 5 s): one `light.turn_off` per round with every target bulb that is not `unavailable` and not (past the minimum window with an off reading at the end of the previous round and still off), for at least the clamped minimum window (default 25 s) and longer while targets are still `unavailable` or `on`, up to 80 s, with no round starting past `post_deadline_seconds` (default 100 s) after the run started. Then a level watch runs to the deadline: every pass checks every non-deliberate target that reads `on`, and sends one batched `light.turn_off` when any of them is eligible — fewer than 2 sends since it last read `off` and no send to it in the last 5 s. An `off` (or `unavailable`) reading resets a bulb's count but never its last-send time, so a bulb at 2 sends that stays `on` is stuck and stays quiet until it reads `off` once. Each pass then waits up to 2 s (capped by the time left), woken early by a heard light command, so a bulb that turns on mid-pass is caught by the next check at most ~2 s later. Between active rounds it listens the same way instead of sleeping deaf, without restarting the round timer. Every heard call is captured with a snapshot of each called entity and its target members and classified with the same rules before the first round. A bulb reads deliberately turned on when a heard turn_on or toggle call turned it on — classified per called entity before group expansion: if the called entity already read `on` with `last_changed` before the call, the call counts as a reaffirm for that entity and all its members (even if those members are also named directly in the same call); otherwise a turn_on counts only when a member reads `off`, or `on` with `last_changed` at or after the call, and a toggle only when it flipped the member on; `unavailable`/`unknown` at capture never counts — or when its own state context, or the context of a containing light that reads `on` (via `group_entities` or the `entity_id` attribute), carries a parent run or any user id that is not one of those reaffirmed calls (matched per call or per `ctx|bulb` pair on mixed calls). A turn_on that only reaffirms an already-on entity or bulb never counts. Once recorded, a bulb stays excluded for the rest of the run, even if a later report carries no context. If the deadline ends the window before the minimum has passed, every target counts as failed so the run reports `ok: false` and keeps the mask for a manual re-run.
4. Clears the helper when the run fully succeeds, or when the mask is invalid; after any other failure the kept mask lets a manual post re-run still restore bulbs. An unclean start (nothing for the switches or the bulbs to do) clears the helper and returns `ok`.

Returns `{"ok": ..., "failed": [...]}` via `stop` + `response_variable`. `mask_invalid` in `failed` means the switches were restored but the bulbs were left as they came up.

## Known limits

- The watch catches late on-reports up to the post deadline; a bulb that first reports `on` after the run has ended is not caught, and the run reports `ok`. Raise `post_deadline_seconds` to watch longer.
- A bulb that keeps reporting a stale `off` for longer than the boot grace plus the minimum window, and only reports `on` once the bulb window has ended, is not caught, and the run reports `ok`. Raise `bulb_min_window_seconds` if your bulbs report state late.
- A bulb that already used its 2 sends and flips `off` and back `on` between two checks (under ~2 s apart) is never seen reading `off`, so its count never resets and it stays on. The run still reports it as failed and keeps the mask.
- The last in-flight call may end just past the post deadline (one call of slack).
- Commands sent while post itself is mid-call are not heard, and neither are scenes or other non-`light` services: only `light` and `homeassistant` turn_on/toggle calls heard during a wait join the deliberate record. Area, device and label targets are expanded where the template supports them; anything else falls back to the state context check. Post's own calls are never heard either: a command that only runs because post called it carries post's context and stays deaf.
- A tap on for a bulb that already booted on inside the window reaffirms an already-on bulb, so it does not count as deliberate and the bulb may be turned off. Only a call that turns the bulb on counts.
- A turn_on to a group that is already on (because one member booted on) counts as a touch-up for every member, so a tap or automation targeting the group will not count as deliberate and its members may be turned off.
- One automation run that reaffirms a group and then, in the same context, deliberately turns on another bulb may see that bulb turned off.
- Two service calls in the same event-loop tick: only the last one is captured (HA `wait_for_trigger` behaviour).
- A call naming exactly the members of an HA light group is treated as a call to that group.
- Only the bulb window and the retry phase check the post deadline. Very slow switch restores can reach the restart hook timeout mid-restore. The mask is then kept, and a manual re-run more than `rerun_window_minutes` later only targets the switches it still has to restore.
- One Z-Wave call blocking longer than the hook timeout still cuts pre: the budget only skips calls that have not started yet.

## Setup order

1. Create the `input_text` helper (max length 255, no `initial` so it restores across restarts).
2. Import the blueprint (GitHub import) so it lands as `asucrews/restart_smart_bulb_mode.yaml`.
3. Create two scripts from it: one with `phase: pre` for the pre-restart hooks list, one with `phase: post` for the post-startup hooks list, both with the same `switches` list, `state_helper` and timing.
4. Point the Restart Hooks integration's options at the two script entities.
