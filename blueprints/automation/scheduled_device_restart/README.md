# scheduled_device_restart/

Scheduled Device Restart blueprint.

## Current version

**v1** — see [`v1/README_scheduled_device_restart_v1.md`](v1/README_scheduled_device_restart_v1.md)

## Summary

Presses each configured restart button in order, one at a time, waiting for each device to drop
off and come back before pressing the next one. Sends one notification at the end, but only if
something went wrong.
