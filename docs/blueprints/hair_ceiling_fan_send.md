# HAIR Ceiling Fan Send

Implementation documentation for `hair_ceiling_fan_send.yaml` (`v1.0.1`).

## Source

- Blueprint: `blueprints/script/hair_ceiling_fan_send/v1/hair_ceiling_fan_send.yaml`
- Blueprint README: `blueprints/script/hair_ceiling_fan_send/v1/README_hair_ceiling_fan_send_v1.md`
- Changelog: `blueprints/script/hair_ceiling_fan_send/v1/CHANGELOG_hair_ceiling_fan_send.md`
- Example: `examples/hair_ceiling_fan_send/living_room_scripts.yaml`

## Scope

Provides a reusable sender script for template fans and template lights backed by HAIR RF button entities across one main transmitter and an optional backup transmitter.

- **Does:** Validate the requested `command`, pick the main transmitter if online and configured for that button (else the backup transmitter if online and configured), press the button, return `{sent: true|false, remote: "main"|"backup"|null}`, and notify when a command cannot be sent.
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

### Main Transmitter Buttons

| Input | Type | Default | Purpose |
|---|---|---|---|
| `main_power_button` | `entity` (`button`) | required | Fan power button on the main transmitter |
| `main_speed_1_button`..`main_speed_6_button` | `entity` (`button`) | required | Fan speed 1–6 buttons on the main transmitter |
| `main_direction_button` | `entity` (`button`) | required | Fan direction button on the main transmitter |
| `main_light_button` | `entity` (`button`) | `""` | Optional fan light button on the main transmitter |

### Backup Transmitter Buttons (optional)

| Input | Type | Default | Purpose |
|---|---|---|---|
| `backup_power_button` | `entity` (`button`) | `""` | Optional backup fan power button |
| `backup_speed_1_button`..`backup_speed_6_button` | `entity` (`button`) | `""` | Optional backup fan speed 1–6 buttons |
| `backup_direction_button` | `entity` (`button`) | `""` | Optional backup fan direction button |
| `backup_light_button` | `entity` (`button`) | `""` | Optional backup fan light button |

## Behavior

- **Mode:** `queued` (`max: 20`, `max_exceeded: silent`) so rapid fan/light calls run sequentially without overlapping.
- **Fields:** `command` (required select: `power`, `speed_1`..`speed_6`, `direction`, `light_on`) and `label` (optional text context for failure notifications).
- **Board selection:** Checks `main` first, then `backup`. A board is eligible only when `command` is valid, its status `binary_sensor` is `'on'`, and its button entity for `command` is non-empty.
- **Success path:** Calls `button.press` on the chosen button and stops with `{sent: true, remote: "main"}` or `{sent: true, remote: "backup"}`.
- **Failure path:** Creates a `persistent_notification`, sends `notify.send_message` to `notify_entity` if configured (`continue_on_error: true`), and stops with `{sent: false, remote: null}`.

## Setup Order

1. Install `blueprints/script/hair_ceiling_fan_send/v1/hair_ceiling_fan_send.yaml` into Home Assistant (`blueprints/script/<namespace>/hair_ceiling_fan_send.yaml`).
2. Create a script instance from `HAIR Ceiling Fan Send (1.0.1)` and bind `fan_name`, `main_remote_status`, the main buttons, and optionally the backup transmitter status/buttons and `notify_entity`.
3. Call the script from your template fan/light actions with `command`, optional `label`, and `response_variable: rf`, checking `rf.sent` before updating helpers.
