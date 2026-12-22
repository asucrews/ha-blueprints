# HAIR Ceiling Fan Send (v1.2.0)

Script blueprint (`domain: script`) that sends HAIR RF button presses for a 6-speed ceiling fan and optional fan light with main-then-backup transmitter fallback, optional per-speed Power, Direction, and Light buttons, multi-press brightness/color stepping with helper tracking, and failure notifications.

## Files

- [`hair_ceiling_fan_send.yaml`](hair_ceiling_fan_send.yaml) (`v1.2.0`, min HA `2026.12.1`)
- [`CHANGELOG_hair_ceiling_fan_send.md`](CHANGELOG_hair_ceiling_fan_send.md)

## How It Works

1. Caller invokes the script with `command` (`power`, `speed_1`..`speed_6`, `direction`, `light_on`, `light_up`, `light_down`, `light_color`, `light_set_level`, `light_set_color`), optional `level` / `color` for target commands, and optional `label`, capturing `response_variable`.
2. For `power`, `direction`, and per-speed light buttons (`light_on`, `light_up`, `light_down`, `light_color`), picks speed N from `speed_helper` (`1`..`6`) or `fallback_speed` (default `1`).
   - `power` / `direction`: when any variant is set on a board, that command uses variant N only (never the single button or another speed); otherwise it uses the single button.
   - `light_on`: uses `*_light_on_N_button` when set, falling back to `*_light_button` when empty.
   - `light_up` / `light_down` / `light_color`: per-speed buttons only (no single-button fallback).
3. For `light_set_level` / `light_set_color`, validates that the matching helper (`light_level_helper` / `light_color_helper`) has a numeric value and the `level` / `color` field is numeric.
   - `light_set_level`: clamps `target` to `1..levels` and presses `light_up` or `light_down` `|target - current|` times.
   - `light_set_color`: clamps `target` to `1..colors` and presses `light_color` `(target - current) mod colors` times (forward only).
   - If already at the target (`0` presses needed), stops immediately with `{sent: true, remote: null, speed: null, presses: 0}` without pressing.
4. Before each press (with `press_gap` ms delay between consecutive presses), checks main transmitter readiness (`main_remote_status == 'on'` and non-empty resolved button), falling back to backup if main is not ready.
5. After each sent press for `light_up`, `light_down`, `light_color`, `light_set_level`, or `light_set_color`, updates `light_level_helper` (clamped `1..levels`) or cycles `light_color_helper` (`1 -> ... -> colors -> 1`) when the helper is configured and valid. Stops immediately on the first failed send and returns `{sent: false, remote: null, speed: null, presses: <sent_so_far>}` with notifications.
6. When all needed presses succeed, returns `{sent: true, remote: "main"|"backup", speed: N|null, presses: <count>}` (`speed` is N for `power` / `direction`, the speed number for `speed_N`, and null for all light commands).

## Script Fields

- `command` (required, `select`): `power`, `speed_1`..`speed_6`, `direction`, `light_on`, `light_up`, `light_down`, `light_color`, `light_set_level`, `light_set_color`.
- `level` (optional, `number`): target brightness level (`1..levels`) for `light_set_level`.
- `color` (optional, `number`): target color index (`1..colors`) for `light_set_color`.
- `label` (optional, `text`, default `""`): context shown in failure notifications (e.g. `"Living Room Ceiling Fan: set_percentage"`). Falls back to `<fan_name>: <command>` when omitted.

## Standards Notes

- `mode: queued` (`max: 20`, `max_exceeded: silent`): ensures rapid fan/light commands press RF buttons in order without overlapping or dropping bursts.
- Controls & Gating (`automation_override`, `blocking_entities`, `extra_conditions`, `respect_others`) are omitted because this is a low-level RF transmitter script invoked directly by template fan/light entities rather than an autonomous automation.
