# CHANGELOG — Scheduled Device Restart

## v1.0.0

Initial release.

- Presses each configured restart button in order, one at a time, waiting for each device to turn
  `unavailable` after the press and come back before pressing the next one, with a short pause
  between devices so two are never restarting at once.
- Already `unavailable` (or missing) buttons are not pressed and are recorded as "offline, not
  restarted"; a button that never goes unavailable is recorded as "did not restart" (including a
  failed press, which does not abort the run).
- A button that goes down and does not come back in time is recorded as "did not come back" and
  stops the run: the rest are recorded as "skipped" without being pressed.
- One summary notification at the end, only if something was recorded and `notify_action` is set
  (a failed notify does not fail the run). `unknown` counts as back.
- `mode: single`, `max_exceeded: silent`. A manual Run does the same work; an HA restart, reload
  or disable mid-run drops the rest until the next day.
