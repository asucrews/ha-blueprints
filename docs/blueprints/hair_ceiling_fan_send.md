# HAIR Ceiling Fan Send

Implementation documentation for `hair_ceiling_fan_send.yaml` (`v1.1.0`).

## Source

- Blueprint: `blueprints/script/hair_ceiling_fan_send/v1/hair_ceiling_fan_send.yaml`
- Blueprint README: `blueprints/script/hair_ceiling_fan_send/v1/README_hair_ceiling_fan_send_v1.md`
- Changelog: `blueprints/script/hair_ceiling_fan_send/v1/CHANGELOG_hair_ceiling_fan_send.md`
- Examples: `examples/hair_ceiling_fan_send/living_room_scripts.yaml`, `examples/hair_ceiling_fan_send/per_speed_scripts.yaml`
- Runtime test: `tests/hair_ceiling_fan_send_runtime.py`

## Scope

Provides a reusable sender script for template fans and template lights backed by HAIR RF button entities across one main transmitter and an optional backup transmitter.

- **Does:** Validate the requested `command`, pick the main transmitter if online and configured for that button (else the backup transmitter if online and configured), press the button, return `{sent: true|false, remote: "main"|"backup"|null, speed: N|null}`, and notify when a command cannot be sent.
- **Does not:** Update helper states directly (callers update helpers when `rf.sent` is true, and `hair_ceiling_fan_remote_sync` syncs handheld presses) or verify physical RF reception.

## Min HA Version

`2026.12.1` (the features used need at least `2024.10.0`: it uses `action:` syntax, `notify.send_message`, `stop:` `response_variable`, and collapsible input sections).

## Inputs

### General & Transmitters

| Input | Type | Default | Purpose |
|---|---|---|---|
| `fan_name` | `text` | required | Fan name used in failure notification titles and fallback labels |
| `main_remote_status` | `entity` (`binary_sensor`) | required | Main transmitter online status (`'on'` = online) |
| `main_remote_name` | `text` | `Main remote` | Main transmitter label for offline messages |
| `backup_remote_status` | `entity` (`binary_sensor`) | `""` | Optional backup transmitter online status (`'on'` = online) |
| `backup_remote_name` | `text` | `Backup remote` | Optional backup transmitter label for offline messages |
| `notify_entity` | `entity` (`notify`) | `""` | Optional `notify` entity alerted on failed sends |
| `speed_helper` | `entity` (`input_select`) | `""` | Optional helper whose state `1`..`6` picks the per-speed Power/Direction button |
| `fallback_speed` | `number` (1-6) | `1` | Speed used when `speed_helper` is empty or not `1`..`6` |

### Main Transmitter Buttons

| Input | Type | Default | Purpose |
|---|---|---|---|
| `main_power_button` | `entity` (`button`) | `""` | Single fan power button, used when no per-speed power buttons are set |
| `main_speed_1_button`..`main_speed_6_button` | `entity` (`button`) | required | Fan speed 1–6 buttons on the main transmitter |
| `main_direction_button` | `entity` (`button`) | `""` | Single fan direction button, used when no per-speed direction buttons are set |
| `main_light_button` | `entity` (`button`) | `""` | Optional fan light button on the main transmitter |

### Main Transmitter: per-speed codes (optional)

| Input | Type | Default | Purpose |
|---|---|---|---|
| `main_power_1_button`..`main_power_6_button` | `entity` (`button`) | `""` | Power button for each fan speed on the main transmitter |
| `main_direction_1_button`..`main_direction_6_button` | `entity` (`button`) | `""` | Direction button for each fan speed on the main transmitter |

### Backup Transmitter Buttons (optional)

| Input | Type | Default | Purpose |
|---|---|---|---|
| `backup_power_button` | `entity` (`button`) | `""` | Optional backup fan power button |
| `backup_speed_1_button`..`backup_speed_6_button` | `entity` (`button`) | `""` | Optional backup fan speed 1–6 buttons |
| `backup_direction_button` | `entity` (`button`) | `""` | Optional backup fan direction button |
| `backup_light_button` | `entity` (`button`) | `""` | Optional backup fan light button |

### Backup Transmitter: per-speed codes (optional)

| Input | Type | Default | Purpose |
|---|---|---|---|
| `backup_power_1_button`..`backup_power_6_button` | `entity` (`button`) | `""` | Power button for each fan speed on the backup transmitter |
| `backup_direction_1_button`..`backup_direction_6_button` | `entity` (`button`) | `""` | Direction button for each fan speed on the backup transmitter |

## Behavior

- **Mode:** `queued` (`max: 20`, `max_exceeded: silent`) so rapid fan/light calls run sequentially without overlapping.
- **Fields:** `command` (required select: `power`, `speed_1`..`speed_6`, `direction`, `light_on`) and `label` (optional text context for failure notifications).
- **Per-speed buttons:** Some remotes send a different Power and Direction code for each fan speed. Per board and per command: if any per-speed button is set, that command uses variant N only; otherwise it uses the board's single button. N is the state of `speed_helper` when it is `1`..`6`, otherwise `fallback_speed`. A missing variant is never replaced by another speed's code or by the single button.
- **Board selection:** Checks `main` first, then `backup`. A board is eligible only when `command` is valid, its status `binary_sensor` is `'on'`, and its resolved button for `command` is non-empty.
- **Success path:** Calls `button.press` on the chosen button and stops with `{sent: true, remote: "main"|"backup", speed: N}`. `speed` is N for `power` and `direction`, the number for `speed_N`, and null for `light_on`.
- **Failure path:** Creates a `persistent_notification`, sends `notify.send_message` to `notify_entity` if configured (`continue_on_error: true`), and stops with `{sent: false, remote: null, speed: null}`. When a per-speed variant is missing the message names it (for example "No Power 3 button configured").

## Setup Order

1. Install `blueprints/script/hair_ceiling_fan_send/v1/hair_ceiling_fan_send.yaml` into Home Assistant (`blueprints/script/<namespace>/hair_ceiling_fan_send.yaml`).
2. Create a script instance from `HAIR Ceiling Fan Send (1.1.0)` and bind `fan_name`, `main_remote_status`, the main buttons (single or per-speed Power/Direction, plus `speed_helper` for the latter), and optionally the backup transmitter status/buttons and `notify_entity`.
3. Call the script from your template fan/light actions with `command`, optional `label`, and `response_variable: rf`, checking `rf.sent` before updating helpers.
