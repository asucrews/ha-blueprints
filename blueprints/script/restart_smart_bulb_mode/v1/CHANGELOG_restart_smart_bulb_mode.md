# CHANGELOG — Restart Smart Bulb Mode

## v1.0.0

Initial release.

- Script blueprint (`mode: single`) implementing the pre-restart and post-startup hooks for the Restart Hooks integration: takes the configured Z-Wave wall switches out of smart bulb mode before a restart and puts them back after startup, restoring each bulb's pre-restart on/off state.
- SBM is changed only through each switch's `select` entity, with the model read from its options (`Enable` → VZW31-SN, `Local and Z-Wave control disabled` → ZEN71). A VZW31 whose `dimmer_mode` select (id ending in `_dimmer_mode`) is not `On/Off mode` is left in SBM and reported as failed in pre; post restores every known-model switch regardless. `dimmer_mode` and `set_config_parameter` are never written.
- Pre snapshots the bulbs into a `<ts>;<groups>` mask in an `input_text` helper before touching any switch (a bulb reading anything but `off` records a 1 bit, so post leaves it alone), refuses to touch switches when the helper does not read the mask back, parks the switches with one service call per phase per target option and settles between phases that sent anything, retries parked-on switches once (plus a half settle before verification), then verifies from states.
- Post waits up to 30 s for the switches and selects, detects models from the now-available options, and restores SBM with at most 3 calls — then, whenever a fresh mask names bulbs to restore (always when switches were restored; on the no-switch-work path only within `rerun_window_minutes`, default 15, so a stale mask on an unrelated later start restores nothing), waits a boot grace when switches were restored and restores those bulbs with one `light.turn_off` per round, with no round starting past `post_deadline_seconds` (default 100 s). The helper is cleared when the run fully succeeds or the mask is invalid, and kept after any other failure for the manual re-run.
- Confirms with `{"ok": ..., "failed": [...]}`: `ok` is true only when every switch reached its target mode (and, in post, every restored bulb reached its target state).
