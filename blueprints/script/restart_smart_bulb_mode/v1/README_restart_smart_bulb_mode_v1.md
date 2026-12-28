# Restart Smart Bulb Mode (v1.0.0)

Script blueprint (`domain: script`) implementing the pre-restart and post-startup hooks that take Z-Wave wall switches out of smart bulb mode (SBM) around a restart.

## Files

- [`restart_smart_bulb_mode.yaml`](restart_smart_bulb_mode.yaml) (`v1.0.0`, min HA `2026.12.1`)
- [`CHANGELOG_restart_smart_bulb_mode.md`](CHANGELOG_restart_smart_bulb_mode.md)

## How It Works

Phase `pre`:

1. Snapshots every bulb's on/off state into a compact mask (`<unix ts>;<one 0/1 bit per bulb, grouped per switch, comma separated>`, e.g. `1766800000;10,1,011`) and writes it to `state_helper` BEFORE touching any switch. Over 255 chars it fails clearly (`mask_too_long`) instead of writing a truncated mask.
2. Per switch (batched phases, one `settle_ms` delay covering every switch between phases): switches with bulbs on are turned on first; every switch in SBM leaves SBM through its own `select`; then each switch is parked back on (bulbs were on) or off (all bulbs were off).
3. Verifies from states and returns `{"ok": ..., "failed": [...]}`.

Phase `post`:

1. Reads and validates the mask (groups and bits must line up with the configured list, timestamp under 24 h old).
2. Turns on every switch that is out of SBM, waits `settle_ms`, selects SBM, waits `settle_ms`.
3. With a valid mask, turns off the bulbs that were off before the restart, polling all of them together (each round commands every available bulb that is still on, then waits 5 s, up to `bulb_wait_seconds`).
4. Clears the helper at the end.
5. With no switch out of SBM (and nothing misconfigured), changes nothing and returns `ok` (unclean start). With no valid mask it still restores the switches, leaves the bulbs as they come up, and reports `ok: false`.

Model detection: the SBM setting is changed only through each switch's `select` entity. An `Enable` option means VZW31-SN (SBM `Enable`, normal `Disable`); a `Local and Z-Wave control disabled` option means ZEN71 (SBM that option, normal `Local and Z-Wave control enabled`). Anything else is left alone and reported as failed. A VZW31 whose `dimmer_mode` select is not `On/Off mode` is left in SBM and reported as failed; `dimmer_mode` is never written.

## Standards Notes

- `mode: single` (`max_exceeded: silent`): a run never overlaps itself; Restart Hooks serializes hook calls, so this only drops overlapping manual runs.
- The `switches` list runs in batched sequential phases rather than `parallel`: the script `parallel` action takes static branches only and cannot fan out over a list. Same-switch writes stay separated by `settle_ms`; a full pre run is two settles plus one service call per switch per phase (about 3–6 s for 9 switches), inside the 10 s hook timeout.
- Every device call uses `continue_on_error: true` with state verification afterwards, so one stuck device lands in `failed` instead of stopping the run.
- Controls & Gating (`automation_override`, `blocking_entities`, `extra_conditions`, `respect_others`) are omitted because this script implements no autonomous device behavior to gate: it only runs as a restart hook (or a manual run that reconciles the same states).
- Manual runs work: pre snapshots the current bulb states and parks the switches; post reconciles to SBM. A manual pre run does NOT capture a real pre-restart state — only a real pre-restart run does.
