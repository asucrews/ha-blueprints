# Scheduled Device Restart

Implementation documentation for `scheduled_device_restart.yaml` (`v1.0.0`).

## Source

- Blueprint: `blueprints/automation/scheduled_device_restart/v1/scheduled_device_restart.yaml`
- Blueprint README: `blueprints/automation/scheduled_device_restart/v1/README_scheduled_device_restart_v1.md`
- Changelog: `blueprints/automation/scheduled_device_restart/v1/CHANGELOG_scheduled_device_restart.md`
- Runtime test: `tests/scheduled_device_restart_runtime.py`
- Example: `examples/scheduled_device_restart/example_scheduled_device_restart_automation.yaml`

## Scope

Restarts a list of devices every day, one at a time and in order, by pressing each device's
restart button and waiting for it to drop off and come back before moving on. Sends one tagged
mobile notification at the end, but only if something went wrong.

- **Does:** press each `restart_buttons` button in order with a `gap_seconds` pause between
  devices; confirm each reboot by waiting for `unavailable` (`offline_timeout_seconds`) and then
  for the return (`return_timeout_seconds`, `unknown` counts as back); record "offline, not
  restarted" (already offline or missing), "did not restart" (never went unavailable, including a
  failed press), "did not come back" (went down and stayed down), and "skipped" (everything after
  a no-return); stop pressing after a no-return so one fault can't take every device down; send
  one summary notification naming device names and reasons; run a manual Run the same way.
- **Does not:** check whether the restart actually fixed the device (only that the button went
  away and came back); recover a run dropped by an HA restart, automation reload, or disable
  mid-run (the rest waits until the next day); or support non-Companion-App notification services
  for the summary (it uses the `notify` action + `data.tag` convention).

## Min HA Version

`2026.12.1` (it uses `triggers:`/`actions:` automation syntax and `- action:` sequence steps).

## Inputs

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
| `notification_message` | `text` (multiline) | summary over `failures` | Notification body; supports templates using `failures` (`entity`, `name`, `reason` per device) |
| `notification_tag` | `text` | `scheduled-device-restart` | Tag so each day's report replaces the previous one |

## Behavior

- **Unique tag per instance:** `notification_tag` replaces the previous day's report on the
  phone. Give each instance its own tag so two instances don't replace each other's reports.
- **Mode:** `single`, `max_exceeded: silent` — one run restarts every device in order; a second
  start while a run is active is dropped silently.
- **Trigger:** `scheduled_time` (`time` at `restart_time`).
- **Conditions:** `extra_conditions` only. A manual Run skips the conditions and does the same
  work, so it also runs when the extra conditions would block a scheduled run.
- **Actions:** a `repeat` `for_each` over the normalized button list (a single button given as a
  string is wrapped into a list). Failures and the stop flag accumulate inside the repeat, and the
  summary notification goes out on the last iteration, because variables set inside a repeat must
  not be read after it ends:
  1. **Earlier device did not come back:** record the button as "skipped", keep the stop flag.
  2. **Button already `unavailable` or missing:** record "offline, not restarted", no press.
  3. **Otherwise:** `button.press` with `continue_on_error: true` (a failed press is recorded as
     "did not restart" by the next wait instead of aborting the run), then `wait_template` for
     `unavailable` up to `offline_timeout_seconds` (`continue_on_timeout: true`): on timeout
     record "did not restart"; on completion `wait_template` for the return (anything but
     `unavailable`, so `unknown` counts as back) up to `return_timeout_seconds`: on timeout record
     "did not come back" and set the stop flag.
  4. **Gap:** `delay` of `gap_seconds` between devices (none after the last one), so two devices
     are never restarting at once.
  5. **Summary (last iteration only):** if anything was recorded and `notify_action` is set, call
     it with `title`, `message`, and `data.tag`, with `continue_on_error: true`.
- **Restarts:** no timers or waits are recovered. An HA restart, an automation reload, or
  disabling the automation mid-run drops the rest of the run until the next day; the next run
  records a dropped device as "offline, not restarted" instead of pressing it.

## Why No Override or Blocking Entities

A daily staggered restart reconciles nothing: there is no target state to hold or return to, so
an automation override or blocking entities would only be checked once at the start. The
`extra_conditions` input gates the run instead, and a manual Run skips it for testing.

## Setup Order

1. Install `blueprints/automation/scheduled_device_restart/v1/scheduled_device_restart.yaml`.
2. Create an automation from `Scheduled Device Restart (1.0.0)`.
3. Bind `restart_buttons` in restart order, set `restart_time`, and configure `notify_action`
   with a per-instance `notification_tag`.
4. Test with the automation's Run action during the day and read the trace: every button is
   pressed in order with the gap between them, and a summary notification arrives only if
   something was recorded.
