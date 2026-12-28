# Restart Smart Bulb Mode (v1.0.1)

Script blueprint (`domain: script`) implementing the pre-restart and post-startup hooks that take Z-Wave wall switches out of smart bulb mode (SBM) around a restart.

## Files

- [`restart_smart_bulb_mode.yaml`](restart_smart_bulb_mode.yaml) (`v1.0.1`, min HA `2026.12.1`)
- [`CHANGELOG_restart_smart_bulb_mode.md`](CHANGELOG_restart_smart_bulb_mode.md)

## How It Works

Phase `pre`:

1. Snapshots every bulb into a compact mask and writes it to `state_helper` BEFORE touching any switch. A bulb that reads anything but `off` records a 1 bit (post leaves it alone); only a bulb that reads `on` counts for the keep-powered decision. If the helper does not read back the new value, pre touches no switch and reports `mask_write_failed`. Over 255 chars it fails clearly (`mask_too_long`) instead of writing a truncated mask.
2. In batched phases (one service call per phase per target option): switches with bulbs on are turned on first; every switch in SBM leaves SBM through its own out option; then each switch is parked back on (bulbs were on) or off (all bulbs were off), with one retry for switches that do not read on. One `settle_ms` delay covers every switch between phases.
3. Verifies from states and returns `{"ok": ..., "failed": [...]}`.

Phase `post`:

1. Waits (up to 30 s) for the configured mode selects and switches to be available again, then detects each switch's model from its now-available options.
2. Restores every known-model switch that is out of SBM in waves packed by bulb count: every restored switch counts all its bulbs, whatever the mask or switch state, because restoring the mode can briefly cut power and reboot bulbs that stayed on. At most `max_bulbs_per_wave` (default 4) bulbs per wave (an over-cap switch restores alone), with `restore_stagger_seconds` (default 3) between waves, so at most one wave's worth of bulbs rejoins Zigbee at a time. Per wave: one turn_on, one settle, one select per SBM option. The pre-only `dimmer_mode` check does not gate post. Settle delays run only when the batch before them sent anything.
3. Whenever the mask is valid (under 24 h old, not more than 300 s in the future) and names bulbs to restore, restores those bulbs: when switches were restored it covers every 0-bit bulb of a fresh mask, but a mask older than `rerun_window_minutes` (default 15) is limited to the bulbs of the switches this run actually restored; on the no-switch-work path only a mask from the last `rerun_window_minutes` restores anything — a stale mask on an unrelated later start restores nothing. Mask age is clamped at 0, so a zero re-run window disables the no-switch-work bulb window entirely. On the switch-restored path each out-of-SBM switch's own state (read right after the entity wait, before post restores power) is compared with its mask group: an all-0 group on a switch that reads `on` means someone turned the lights on at the wall while HA was down, so its bulbs are left alone; a group with a 1 bit on a switch that reads `off`, while one of its bulbs still reads `on`, means someone turned them off, so every bulb of that switch is turned off (re-powering in SBM would boot them at 100%). Without a bulb reading `on`, the 1 bits may all come from bulbs that were unavailable at snapshot: the mask decides. An `unavailable`/`unknown` switch falls back to the mask. Waits a boot grace when switches were restored (`bulb_boot_grace_seconds`, default 8), then every round sends one `light.turn_off` with every target bulb that is not `unavailable` and not (past the minimum window with an off reading at the end of the previous round and still off), for at least the clamped minimum window (`bulb_min_window_seconds`, default 25, capped by `bulb_wait_seconds`) and longer while targets are still `unavailable` or `on`, up to `bulb_wait_seconds` (default 80), with no round starting past `post_deadline_seconds` (default 100) after the run started. If the deadline ends the window before the minimum has passed, every target counts as failed so the run reports `ok: false` and keeps the mask for a manual re-run.
4. Clears the helper when the run fully succeeds, or when the mask is invalid; after any other failure the kept mask lets a manual post re-run still restore bulbs. An unclean start (nothing for the switches or the bulbs to do) clears the helper and reports `ok`.
5. With no valid mask it still restores the switches, leaves the bulbs as they come up, and reports `ok: false` (`mask_invalid` in `failed`).

Model detection: the SBM setting is changed only through each switch's `select` entity. An `Enable` option means VZW31-SN (SBM `Enable`, normal `Disable`); a `Local and Z-Wave control disabled` option means ZEN71 (SBM that option, normal `Local and Z-Wave control enabled`). Anything else is left alone and reported as failed. A VZW31 whose `dimmer_mode` select (entity id ending in `_dimmer_mode`) is not `On/Off mode` is left in SBM and reported as failed — pre-only; post restores every known-model switch. `dimmer_mode` and `set_config_parameter` are never written.

## Known limits

- If pre fails to park a switch on (device failure or the 10 s hook cap), post reads the still-off switch as a wall-off and turns those bulbs off; the pre failure itself is reported by the pre run's result.
- After a failed switch restore, a manual re-run reads the powered switch as wall-on and leaves its bulbs alone while it retries the restore.
- Bulbs still unavailable when post reads states lose the wall-off signal (nothing reads on) and fall back to the mask.
- A bulb that keeps reporting a stale `off` for longer than the boot grace plus the minimum window, and only then reports `on`, is not caught, and the run reports `ok`. Raise `bulb_min_window_seconds` if bulbs report state late.
- Only the bulb window checks the post deadline. Very slow switch restores can reach the restart hook timeout mid-restore. The mask is then kept, and a manual re-run more than `rerun_window_minutes` later only targets the switches it still has to restore.

## Standards Notes

- `mode: single` (`max_exceeded: silent`): a run never overlaps itself; Restart Hooks serializes hook calls, so this only drops overlapping manual runs.
- The `switches` list runs in batched sequential calls rather than `parallel`: the script `parallel` action takes static branches only and cannot fan out over a list. A multi-entity service call commands every entity (HA gathers them with `return_exceptions=True`), so batching is kept; one call with a list reaches the Z-Wave nodes while `continue_on_error` keeps one failure from aborting the run. Same-switch writes stay separated by `settle_ms`; pre runs 5 device calls normally (6 when the retry fires) plus the helper write. Post restores the switches in bulb-count waves with a stagger gap instead of all at once, and spares repeats only for bulbs off since before the minimum window passed, so a congested mesh clears faster without losing a lone command to a stale off reading.
- Every device call uses `continue_on_error: true` with state verification afterwards, so one stuck device lands in `failed` instead of stopping the run.
- Controls & Gating (`automation_override`, `blocking_entities`, `extra_conditions`, `respect_others`) are omitted because this script implements no autonomous device behavior to gate: it only runs as a restart hook (or a manual run that reconciles the same states).
- Manual runs work: pre snapshots the current bulb states and parks the switches; post reconciles to SBM. A manual pre run does NOT capture a real pre-restart state — only a real pre-restart run does.
