# Scheduled Device Restart v1

Presses each configured restart button in order, one at a time, waiting for each device to drop
off and come back before pressing the next one. Sends one notification at the end, but only if
something went wrong.

## Files

- `scheduled_device_restart.yaml` — automation blueprint (`v1.0.0`).
- `CHANGELOG_scheduled_device_restart.md` — version history.

## What the Blueprint Does

- **Trigger (`scheduled_time`):** daily at `restart_time` (a time trigger). A manual Run does the
  same work (it skips the conditions).
- **Per button, in `restart_buttons` order:**
  1. Already `unavailable` (or missing): not pressed, recorded as "offline, not restarted".
  2. Otherwise `button.press` (a failed press does not abort the run: the button then never goes
     unavailable, so the offline wait records "did not restart"), then wait up to
     `offline_timeout_seconds` for the button to turn `unavailable`.
  3. Once it went unavailable, wait up to `return_timeout_seconds` for it to come back
     (`unknown` counts as back). On timeout it is recorded as "did not come back" and the run
     stops: the remaining buttons are recorded as "skipped" without being pressed, so one
     network fault can't take every device down.
- **Gap:** a `gap_seconds` pause separates devices, so two are never restarting at once; no pause
  after the last one.
- **Notification:** one summary listing device names and reasons, only if anything was recorded,
  and only if `notify_action` is set. A failed notify call does not fail the run.
- **Mode (`single`, `max_exceeded: silent`):** one run restarts every device in order; a second
  start while a run is active is dropped silently.

## Message Template Variables

`notification_message` (and `notification_title`) can be static text or Jinja templates with this
variable available at send time:

- `failures` — a list of `entity`, `name` (friendly name, or the entity ID when there is none)
  and `reason` for each device that did not restart cleanly. Reasons are "offline, not
  restarted", "did not restart", "did not come back", and "skipped".

## Notes & Limits

- **Restart buttons only:** point `restart_buttons` at buttons that reboot the device (for
  example `button.example_device_restart`), never safe-mode, factory-reset, or other destructive
  buttons.
- **Restart/reload behaviour:** an HA restart, an automation reload, or disabling the automation
  mid-run drops the rest of the run until the next day. A device taken down by a dropped run is
  left alone: the next run records it as "offline, not restarted" instead of pressing it.
- **No automation override or blocking entities:** a daily staggered restart reconciles nothing,
  so there is nothing for an override to reconcile to; `extra_conditions` gates the run instead.
- **Minimum HA version:** `2026.12.1`.

## Key Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `restart_buttons` | `entity` (`button`, multiple) | required | Buttons that reboot the devices, restarted in order |
| `restart_time` | `time` | `04:00:00` | Time of day the run starts |
| `gap_seconds` | `number` (0-600 s) | `60` | Pause after each device comes back; 0 = none |
| `offline_timeout_seconds` | `number` (5-600 s) | `60` | Wait for `unavailable` after a press before "did not restart" |
| `return_timeout_seconds` | `number` (10-1800 s) | `180` | Wait for the return before "did not come back" and stopping |
| `extra_conditions` | `condition` | `[]` | Extra conditions for scheduled runs (a manual Run skips them) |
| `notify_action` | `text` | empty | Full notify action name (e.g. `notify.mobile_app_example_phone`); empty = no notification |
| `notification_title` | `text` | `Device restart issues` | Restart summary notification title |
| `notification_message` | `text` (multiline) | summary over `failures` | Notification body (supports templates using `failures`) |
| `notification_tag` | `text` | `scheduled-device-restart` | Tag so each day's report replaces the previous one |

## Setup

1. Create an automation from `Scheduled Device Restart (1.0.0)` in the Home Assistant UI (or YAML).
2. Select the `restart_buttons` in the order they should restart, set `restart_time`, and configure
   `notify_action` with a unique `notification_tag` per instance.
3. Test with the automation's Run action during the day and read the trace: it restarts every
   device in order, with the gap between them.
