# CHANGELOG — Restart Smart Bulb Mode

## v1.0.0

Initial release.

- Script blueprint (`mode: single`) implementing the pre-restart and post-startup hooks for the Restart Hooks integration: takes the configured Z-Wave wall switches out of smart bulb mode before a restart and puts them back after startup, restoring each bulb's pre-restart on/off state.
- SBM is changed only through each switch's `select` entity, with the model read from its options (`Enable` → VZW31-SN, `Local and Z-Wave control disabled` → ZEN71). VZW31 switches whose `dimmer_mode` is not `On/Off mode` are left in SBM and reported as failed; `dimmer_mode` is never written.
- Pre snapshots the bulbs into a `<ts>;<groups>` mask in an `input_text` helper before touching any switch, parks the switches per D3 with one `settle_ms` delay (default 1000) covering every switch between phases, then verifies from states.
- Post restores SBM on every switch that is out of it, then — only with a fresh mask — turns off the bulbs that were off, polling them together up to `bulb_wait_seconds` (default 60), and clears the helper.
- Confirms with `{"ok": ..., "failed": [...]}`: `ok` is true only when every switch reached its target mode (and, in post, every restored bulb reached its target state).
