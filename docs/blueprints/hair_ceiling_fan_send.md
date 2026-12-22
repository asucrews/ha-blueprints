# HAIR Ceiling Fan Send

Implementation documentation for `hair_ceiling_fan_send.yaml` (`v1.2.0`).

## Source

- Blueprint: `blueprints/script/hair_ceiling_fan_send/v1/hair_ceiling_fan_send.yaml`
- Blueprint README: `blueprints/script/hair_ceiling_fan_send/v1/README_hair_ceiling_fan_send_v1.md`
- Changelog: `blueprints/script/hair_ceiling_fan_send/v1/CHANGELOG_hair_ceiling_fan_send.md`
- Examples: `examples/hair_ceiling_fan_send/living_room_scripts.yaml`, `examples/hair_ceiling_fan_send/per_speed_scripts.yaml`
- Runtime test: `tests/hair_ceiling_fan_send_runtime.py`

## Scope

Provides a reusable sender script for template fans and template lights backed by HAIR RF button entities across one main transmitter and an optional backup transmitter.

- **Does:** Validate the requested `command` (and `level`/`color` fields for target commands), pick the main transmitter if online and configured for that button (else the backup transmitter if online and configured), press the button (once or in a `press_gap`-spaced burst), update light level/color helpers after each sent press, return `{sent: true|false, remote: "main"|"backup"|null, speed: N|null, presses: int}`, and notify when a command cannot be sent.
- **Does not:** Verify physical RF reception by the fan/light, or update fan state helpers (callers update fan helpers when `rf.sent` is true, and `hair_ceiling_fan_remote_sync` syncs handheld presses).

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
| `speed_helper` | `entity` (`input_select`) | `""` | Optional helper whose state `1`..`6` picks the per-speed Power/Direction/Light button |
| `fallback_speed` | `number` (1-6) | `1` | Speed used when `speed_helper` is empty or not `1`..`6` |

### Light Brightness & Color (optional)

| Input | Type | Default | Purpose |
|---|---|---|---|
| `light_level_helper` | `entity` (`input_number`) | `""` | Optional helper tracking light brightness level (`1..levels`) |
| `light_color_helper` | `entity` (`input_number`) | `""` | Optional helper tracking light color index (`1..colors`) |
| `levels` | `number` (1-100) | `15` | Number of brightness steps supported by the fan light |
| `colors` | `number` (1-20) | `3` | Number of color temperatures cycled by the Color button |
| `press_gap` | `number` (0-10000 ms) | `600` | Delay between presses during `light_set_level` and `light_set_color` |

### Main Transmitter Buttons

| Input | Type | Default | Purpose |
|---|---|---|---|
| `main_power_button` | `entity` (`button`) | `""` | Single fan power button, used when no per-speed power buttons are set |
| `main_speed_1_button`..`main_speed_6_button` | `entity` (`button`) | required | Fan speed 1–6 buttons on the main transmitter |
| `main_direction_button` | `entity` (`button`) | `""` | Single fan direction button, used when no per-speed direction buttons are set |
| `main_light_button` | `entity` (`button`) | `""` | Optional fan light button on the main transmitter (also fallback for empty `main_light_on_N_button`) |

### Main Transmitter: per-speed codes (optional)

| Input | Type | Default | Purpose |
|---|---|---|---|
| `main_power_1_button`..`main_power_6_button` | `entity` (`button`) | `""` | Power button for each fan speed on the main transmitter |
| `main_direction_1_button`..`main_direction_6_button` | `entity` (`button`) | `""` | Direction button for each fan speed on the main transmitter |

### Main Transmitter: per-speed light codes (optional)

| Input | Type | Default | Purpose |
|---|---|---|---|
| `main_light_on_1_button`..`main_light_on_6_button` | `entity` (`button`) | `""` | Light on/off button for each speed on the main transmitter (falls back to `main_light_button` when empty) |
| `main_light_up_1_button`..`main_light_up_6_button` | `entity` (`button`) | `""` | Light brightness up button for each speed on the main transmitter |
| `main_light_down_1_button`..`main_light_down_6_button` | `entity` (`button`) | `""` | Light brightness down button for each speed on the main transmitter |
| `main_light_color_1_button`..`main_light_color_6_button` | `entity` (`button`) | `""` | Light color button for each speed on the main transmitter |

### Backup Transmitter Buttons (optional)

| Input | Type | Default | Purpose |
|---|---|---|---|
| `backup_power_button` | `entity` (`button`) | `""` | Optional backup fan power button |
| `backup_speed_1_button`..`backup_speed_6_button` | `entity` (`button`) | `""` | Optional backup fan speed 1–6 buttons |
| `backup_direction_button` | `entity` (`button`) | `""` | Optional backup fan direction button |
| `backup_light_button` | `entity` (`button`) | `""` | Optional backup fan light button (also fallback for empty `backup_light_on_N_button`) |

### Backup Transmitter: per-speed codes (optional)

| Input | Type | Default | Purpose |
|---|---|---|---|
| `backup_power_1_button`..`backup_power_6_button` | `entity` (`button`) | `""` | Power button for each fan speed on the backup transmitter |
| `backup_direction_1_button`..`backup_direction_6_button` | `entity` (`button`) | `""` | Direction button for each fan speed on the backup transmitter |

### Backup Transmitter: per-speed light codes (optional)

| Input | Type | Default | Purpose |
|---|---|---|---|
| `backup_light_on_1_button`..`backup_light_on_6_button` | `entity` (`button`) | `""` | Light on/off button for each speed on the backup transmitter (falls back to `backup_light_button` when empty) |
| `backup_light_up_1_button`..`backup_light_up_6_button` | `entity` (`button`) | `""` | Light brightness up button for each speed on the backup transmitter |
| `backup_light_down_1_button`..`backup_light_down_6_button` | `entity` (`button`) | `""` | Light brightness down button for each speed on the backup transmitter |
| `backup_light_color_1_button`..`backup_light_color_6_button` | `entity` (`button`) | `""` | Light color button for each speed on the backup transmitter |

## Behavior

- **Mode:** `queued` (`max: 20`, `max_exceeded: silent`) so rapid fan/light calls run sequentially without overlapping.
- **Fields:** `command` (required select: `power`, `speed_1`..`speed_6`, `direction`, `light_on`, `light_up`, `light_down`, `light_color`, `light_set_level`, `light_set_color`), optional `level` (`1..levels`), optional `color` (`1..colors`), and optional `label` (text context for failure notifications).
- **Per-speed buttons:** N is the state of `speed_helper` when it is `1`..`6`, otherwise `fallback_speed`. For `power` and `direction`, if any per-speed button is set on a board, that board uses variant N only (never the single button or another speed). For `light_on`, variant N is used when set, falling back to `*_light_button` when empty. For `light_up`, `light_down`, and `light_color`, only per-speed buttons exist (no fallback).
- **Single-press light steps (`light_up`, `light_down`, `light_color`):** Always send one press when a board is ready. If the matching helper (`light_level_helper` / `light_color_helper`) is configured and valid (`has_value()` and numeric), step it (`1..levels` clamped for up/down, `1..colors` wrapping for color); if empty or unavailable, still send without updating the helper.
- **Target light commands (`light_set_level`, `light_set_color`):** Require a configured, valid helper and numeric field; otherwise fail without pressing (`{sent: false, remote: null, speed: null, presses: 0}`). Level presses `|target - current|` times clamped to `1..levels`; color presses `(target - current) mod colors` times forward-only. Delays `press_gap` ms between presses, re-checks board readiness before each press, updates the helper after each sent press, and stops on the first failed send. Already-at-target returns `{sent: true, remote: null, speed: null, presses: 0}` without pressing.
- **Success path:** Calls `button.press` and stops with `{sent: true, remote: "main"|"backup"|null, speed: N|null, presses: int}`. `speed` is N for `power` and `direction`, the number for `speed_N`, and null for all light commands.
- **Failure path:** Creates a `persistent_notification`, sends `notify.send_message` to `notify_entity` if configured (`continue_on_error: true`), and stops with `{sent: false, remote: null, speed: null, presses: <sent_so_far>}`.

## Setup Order

1. Install `blueprints/script/hair_ceiling_fan_send/v1/hair_ceiling_fan_send.yaml` into Home Assistant (`blueprints/script/<namespace>/hair_ceiling_fan_send.yaml`).
2. Create a script instance from `HAIR Ceiling Fan Send (1.2.0)` and bind `fan_name`, `main_remote_status`, the main buttons (single or per-speed Power/Direction/Light, plus `speed_helper`), optional `light_level_helper` / `light_color_helper` / `levels` / `colors` / `press_gap`, and optionally the backup transmitter status/buttons and `notify_entity`.
3. Call the script from your template fan/light actions with `command`, optional `level` / `color` / `label`, and `response_variable: rf`, checking `rf.sent` before updating fan helpers.
