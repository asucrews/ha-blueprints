# HAIR Ceiling Fan Send (v1.1.0)

Script blueprint (`domain: script`) that sends HAIR RF button presses for a 6-speed ceiling fan (and optional fan light) with main-then-backup transmitter fallback, optional per-speed Power and Direction buttons, and failure notifications.

## Files

- [`hair_ceiling_fan_send.yaml`](hair_ceiling_fan_send.yaml) (`v1.1.0`, min HA `2026.12.1`)
- [`CHANGELOG_hair_ceiling_fan_send.md`](CHANGELOG_hair_ceiling_fan_send.md)

## How It Works

1. Caller invokes the script with `command` (`power`, `speed_1`..`speed_6`, `direction`, `light_on`) and optional `label`, capturing `response_variable`.
2. For `power` and `direction`, picks speed N: the state of `speed_helper` when it is `1`..`6`, otherwise `fallback_speed` (default `1`). A board with any per-speed button set for that command uses variant N only; a board with none uses its single button.
3. Checks main transmitter readiness: `command` is valid, `main_remote_status` is `'on'`, and the resolved button for that command is non-empty.
4. If main is not ready, checks backup transmitter readiness the same way with `backup_remote_status` and the backup buttons.
5. When a board is ready, presses the selected `button.*` entity via `button.press` and returns `{sent: true, remote: "main"|"backup", speed: N}` (`speed` is null for `light_on`).
6. When the command is unknown or neither board can send, creates a persistent notification (naming the missing variant when that is the cause), sends `notify.send_message` to `notify_entity` (when configured, with `continue_on_error: true`), and returns `{sent: false, remote: null, speed: null}`.

## Script Fields

- `command` (required, `select`): one of `power`, `speed_1`, `speed_2`, `speed_3`, `speed_4`, `speed_5`, `speed_6`, `direction`, `light_on`.
- `label` (optional, `text`, default `""`): context shown in failure notifications (e.g. `"Living Room Ceiling Fan: set_percentage"`). Falls back to `<fan_name>: <command>` when omitted.

## Standards Notes

- `mode: queued` (`max: 20`, `max_exceeded: silent`): ensures rapid fan/light commands press RF buttons in order without overlapping or dropping bursts.
- Controls & Gating (`automation_override`, `blocking_entities`, `extra_conditions`, `respect_others`) are omitted because this is a low-level RF transmitter script invoked directly by template fan/light entities rather than an autonomous automation.
