# device_offline_alert/

Device Offline Alert blueprint.

## Current version

**v1** — see [`v1/README_device_offline_alert_v1.md`](v1/README_device_offline_alert_v1.md)

## Summary

Monitors an entity for a sustained offline state (either `unavailable`/`unknown` or any state other than an expected online value) for a configurable duration, sends a tagged mobile notification when offline, clears the notification automatically on recovery, and checks status on Home Assistant start and automation reload so `for:` timers lost across restarts or reloads still fire reliably and stale alerts are cleared if the device recovered while Home Assistant was down.
