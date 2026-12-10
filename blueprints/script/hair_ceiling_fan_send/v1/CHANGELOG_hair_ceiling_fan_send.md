# CHANGELOG — HAIR Ceiling Fan Send

## v1.0.1 — 2026-12-10 — Minimum Home Assistant 2026.12.1 (#56)

- Minimum Home Assistant version raised to 2026.12.1 (`min_version`). No behaviour change.

## v1.0.0

Initial release.

- Script blueprint (`mode: queued`, `max: 20`, `max_exceeded: silent`) for sending HAIR ceiling fan and fan-light RF button presses (`power`, `speed_1`..`speed_6`, `direction`, `light_on`).
- Main-first, optional-backup transmitter failover: selects a board only when its status `binary_sensor` is `'on'` and it has a button configured for the requested command.
- Optional light buttons (`main_light_button`, `backup_light_button`) and optional full backup transmitter set.
- Creates a persistent notification and optionally calls `notify.send_message` (`continue_on_error: true`) when no board can send or the command is unknown, returning `{sent: false, remote: null}` (or `{sent: true, remote: "main"|"backup"}` on success).
