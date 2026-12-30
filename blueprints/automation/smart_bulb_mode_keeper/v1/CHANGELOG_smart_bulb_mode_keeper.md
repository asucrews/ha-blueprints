# CHANGELOG — Smart Bulb Mode Keeper

## v1.0.0

Initial release.

- Keeps one Z-Wave switch (VZW31-SN or ZEN71) in smart bulb mode: when its mode select reads something other than the SBM option for `out_of_sbm_for_s`, the SBM option is written back through `select.select_option` and read back.
- Triggers: select out of SBM for `out_of_sbm_for_s` (template trigger, `unavailable` / `unknown` ignored); node status `dead` → `alive` for 10 s (optional sensor); Home Assistant start after `start_delay_s`; `automation_reloaded` (a reload drops the `for:` timer; honours the `out_of_sbm_for_s` rule by waiting out the remainder, then the same busy, reachability and already-in-SBM gates; no `notify_service` push on a reload).
- Model detection from the select's options (`Enable` = VZW31-SN, `Local and Z-Wave control disabled` = ZEN71); anything else is reported and left alone.
- `busy_entities`: waits for them to be off, settles, re-reads the select; checked at the start and right before every write.
- Z-Wave health check: pings a dead node or unavailable switch/select (stops once it answers); no write while the node is still dead.
- Write retries (`write_attempts`, `write_retry_s`, `write_verify_timeout_s`).
- Records the bulbs right before the first real write (after the busy wait); when nothing is written, no bulb is touched.
- Restores each listed bulb's recorded on/off state after SBM is back (`unavailable` / `unknown` count as off), waits up to `bulb_wait_s`, then `bulb_boot_grace_s` (default 10 s) so a bulb that reports its old state and then reboots into its power-on state is still corrected, retries once, and leaves bulbs named by a deliberate `light` or `homeassistant` turn_on / turn_off / toggle call (or a listed group) alone.
- Per-switch persistent notification on failure, dismissed on success; optional `notify_service`.
- `mode: single`, `max_exceeded: silent`.
