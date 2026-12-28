# CHANGELOG — Restart Smart Bulb Mode

## v1.0.1

- Post restores the switches in waves instead of all at once: switches with no bulbs to turn off go first in one batch, then the rest in groups of three with `restore_stagger_seconds` (default 3) between waves, so the bulbs do not all rejoin Zigbee at once. Batching is kept for the calls themselves: HA commands every entity in a multi-entity service call, and `continue_on_error` keeps one failure from aborting the run.
- Bulb rounds skip bulbs confirmed `off` in two consecutive rounds (round one always sends, keeping the stale-off protection), cutting Zigbee traffic while the mesh is congested.
- New defaults from the first live test: `bulb_wait_seconds` 80 (was 60), `post_deadline_seconds` 110 (was 100).
- Wall-paddle respect on the switch-restored path: an all-0 mask group on a switch that reads `on` means someone turned the lights on at the wall while HA was down, so its bulbs are left alone; a group with a 1 bit on a switch that reads `off`, while one of its bulbs still reads `on`, means someone turned them off, so every bulb of that switch is turned off. Without a bulb reading `on`, the 1 bits may all come from bulbs that were unavailable at snapshot, so the mask decides and an `unavailable`/`unknown` switch falls back to the mask. The no-switch-work path is unchanged.

## v1.0.0

Initial release.

- Script blueprint (`mode: single`) implementing the pre-restart and post-startup hooks for the Restart Hooks integration: takes the configured Z-Wave wall switches out of smart bulb mode before a restart and puts them back after startup, restoring each bulb's pre-restart on/off state.
- SBM is changed only through each switch's `select` entity, with the model read from its options (`Enable` → VZW31-SN, `Local and Z-Wave control disabled` → ZEN71). A VZW31 whose `dimmer_mode` select (id ending in `_dimmer_mode`) is not `On/Off mode` is left in SBM and reported as failed in pre; post restores every known-model switch regardless. `dimmer_mode` and `set_config_parameter` are never written.
- Pre snapshots the bulbs into a `<ts>;<groups>` mask in an `input_text` helper before touching any switch (a bulb reading anything but `off` records a 1 bit, so post leaves it alone), refuses to touch switches when the helper does not read the mask back, parks the switches with one service call per phase per target option and settles between phases that sent anything, retries parked-on switches once (plus a half settle before verification), then verifies from states.
- Post waits up to 30 s for the switches and selects, detects models from the now-available options, and restores SBM with at most 3 calls — then, whenever a fresh mask names bulbs to restore, restores those bulbs with one `light.turn_off` per round: when switches were restored it covers every 0-bit bulb of a fresh mask, but a mask older than `rerun_window_minutes` (default 15) is limited to the bulbs of the switches this run actually restored, and on the no-switch-work path only a mask from the last `rerun_window_minutes` restores anything. Mask age is clamped at 0, so a zero re-run window disables the no-switch-work bulb window entirely. No round starts past `post_deadline_seconds` (default 100 s). The helper is cleared when the run fully succeeds or the mask is invalid, and kept after any other failure for the manual re-run.
- Confirms with `{"ok": ..., "failed": [...]}`: `ok` is true only when every switch reached its target mode (and, in post, every restored bulb reached its target state).
