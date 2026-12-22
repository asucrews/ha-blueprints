# CHANGELOG — HAIR Ceiling Fan Send

## v1.2.0 — 2026-12-22 — Per-speed light codes, brightness levels, and color stepping (#116)

- Added optional per-speed light button inputs for main and backup transmitters (`main_light_on_1_button`..`6`, `main_light_up_1_button`..`6`, `main_light_down_1_button`..`6`, `main_light_color_1_button`..`6`, and the same 24 for `backup_*`), picked by `speed_helper` / `fallback_speed`. Empty `*_light_on_N_button` variants fall back to `main_light_button` / `backup_light_button`; `light_up`, `light_down`, and `light_color` require a per-speed button for the active speed.
- Added new `command` options: `light_up`, `light_down`, `light_color` (single press each), `light_set_level` (optional `level` field), and `light_set_color` (optional `color` field).
- Added optional `light_level_helper`, `light_color_helper` (`input_number`), `levels` (default `15`), `colors` (default `3`), and `press_gap` (default `600` ms). `light_set_level` presses `|target - current|` times clamped to `1..levels`; `light_set_color` presses `(target - current) mod colors` times forward-only. Helpers are guarded with `has_value()` and updated after each sent press; multi-press bursts stop on the first failed send.
- Response object adds `presses` (`int`, number of button presses actually sent).
- Backward compatible: 1.1.0-style instances load and behave unchanged.

## v1.1.0 — 2026-12-17 — Per-speed Power and Direction buttons

- Added optional inputs `main_power_1_button`..`main_power_6_button` and `main_direction_1_button`..`main_direction_6_button` (and the same twelve for the backup transmitter) for remotes that send a different Power and Direction code for each fan speed. Per board and per command: when any variant is set, that command uses variant N only; otherwise it uses the board's single button, as before.
- Added optional `speed_helper` (an `input_select` with options `1`..`6`) and `fallback_speed` (1-6, default 1). N is the helper's state when it is `1`..`6`; otherwise (`off`, `unknown`, `unavailable`, or no helper) N is `fallback_speed`.
- A missing variant is never sent: the board is treated as not ready (the backup is tried), and when no board can send, the notification names the variant (for example "No Power 3 button configured").
- `main_power_button` and `main_direction_button` are now optional (default `""`) so an instance can use only per-speed buttons.
- The response gains `speed`: N for `power` and `direction`, the number for `speed_N`, and null for `light_on` and for not-sent. `sent` and `remote` keep their meaning.
- Backward compatible: an instance written for 1.0.1 loads and behaves unchanged.
- Added `tests/hair_ceiling_fan_send_runtime.py` (offline HA script-runtime checks).

## v1.0.1 — 2026-12-10 — Minimum Home Assistant 2026.12.1 (#56)

- Minimum Home Assistant version raised to 2026.12.1 (`min_version`). No behaviour change.

## v1.0.0

Initial release.

- Script blueprint (`mode: queued`, `max: 20`, `max_exceeded: silent`) for sending HAIR ceiling fan and fan-light RF button presses (`power`, `speed_1`..`speed_6`, `direction`, `light_on`).
- Main-first, optional-backup transmitter failover: selects a board only when its status `binary_sensor` is `'on'` and it has a button configured for the requested command.
- Optional light buttons (`main_light_button`, `backup_light_button`) and optional full backup transmitter set.
- Creates a persistent notification and optionally calls `notify.send_message` (`continue_on_error: true`) when no board can send or the command is unknown, returning `{sent: false, remote: null}` (or `{sent: true, remote: "main"|"backup"}` on success).
