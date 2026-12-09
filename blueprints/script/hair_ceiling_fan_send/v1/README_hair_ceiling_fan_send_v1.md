# HAIR Ceiling Fan Send (v1.0.0)

Script blueprint (`domain: script`) that sends HAIR RF button presses for a 6-speed ceiling fan (and optional fan light) with main-then-backup transmitter fallback and failure notifications.

## Files

- [`hair_ceiling_fan_send.yaml`](hair_ceiling_fan_send.yaml) (`v1.0.0`, min HA `2024.10.0`)
- [`CHANGELOG_hair_ceiling_fan_send.md`](CHANGELOG_hair_ceiling_fan_send.md)

## How It Works

1. Caller invokes the script with `command` (`power`, `speed_1`..`speed_6`, `direction`, `light_on`) and optional `label`, capturing `response_variable`.
2. Checks main transmitter readiness: `command` is valid, `main_remote_status` is `'on'`, and the main button input for that command is non-empty.
3. If main is not ready, checks backup transmitter readiness: `backup_remote_status` is `'on'` and the backup button input for that command is non-empty.
4. When a board is ready, presses the selected `button.*` entity via `button.press` and returns `{sent: true, remote: "main"}` or `{sent: true, remote: "backup"}`.
5. When the command is unknown or neither board can send, creates a persistent notification, sends `notify.send_message` to `notify_entity` (when configured, with `continue_on_error: true`), and returns `{sent: false, remote: null}`.

## Script Fields

- `command` (required, `select`): one of `power`, `speed_1`, `speed_2`, `speed_3`, `speed_4`, `speed_5`, `speed_6`, `direction`, `light_on`.
- `label` (optional, `text`, default `""`): context shown in failure notifications (e.g. `"Living Room Ceiling Fan: set_percentage"`). Falls back to `<fan_name>: <command>` when omitted.

## Standards Notes

- `mode: queued` (`max: 20`, `max_exceeded: silent`): ensures rapid fan/light commands press RF buttons in order without overlapping or dropping bursts.
- Controls & Gating (`automation_override`, `blocking_entities`, `extra_conditions`, `respect_others`) are omitted because this is a low-level RF transmitter script invoked directly by template fan/light entities rather than an autonomous automation.
