# blueprints/script/

Active script blueprints.

## Blueprints

1. [`witb_switch_light_profiles/`](witb_switch_light_profiles/README.md) — WITB Lights Hook Scripts (VZW31-SN and ZEN71 profiles) (v1)
   - Resilient ON/OFF hook scripts for smart bulbs behind an Inovelli VZW31-SN dimmer (v2.4.2) or a Zooz ZEN71 switch (v1.0.3).
   - Optional Smart Bulb Mode recovery, Z-Wave health check, recheck loops, and notifications.

2. [`hair_ceiling_fan_send/`](hair_ceiling_fan_send/README.md) — HAIR Ceiling Fan Send (v1)
   - Sends HAIR ceiling fan and fan-light button presses with main-then-backup transmitter fallback and failure notifications.

3. [`group_set_state/`](group_set_state/README.md) — Set group state (v1)
   - Turns a group of `light`, `fan`, `switch`, or `input_boolean` entities on or off, with optional opposite-state filtering for toggle-controlled devices.

4. [`group_toggle/`](group_toggle/README.md) — Group toggle (v1)
   - Toggles a group of lights together (any on turns all off; otherwise all on with optional brightness and color temperature).

5. [`away_arm_check/`](away_arm_check/README.md) — Leave and arm with checks (v1)
   - Runs optional pre-arm scripts sequentially, secures locks and covers, waits for confirmation, and arms an alarm panel (or notifies on failure).

6. [`restart_hook_test/`](restart_hook_test/README.md) — Restart Hook Test (v1)
   - Test hook for the Restart Hooks integration: logs the hook variables, optionally sleeps past the hook timeout, then confirms with `{"ok": ...}`.

7. [`restart_smart_bulb_mode/`](restart_smart_bulb_mode/README.md) — Restart Smart Bulb Mode (v1)
   - Pre/post-restart hooks for the Restart Hooks integration: takes the switches out of SBM before a restart and restores SBM plus bulb states after startup.
