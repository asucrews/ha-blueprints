# halo_display_sync/

Halo Display Sync blueprint.

## Current version

**v1** — see [`v1/README_halo_display_sync_v1.md`](v1/README_halo_display_sync_v1.md)

## Summary

Keeps a display device's LED ring and screen backlight synchronized with a daily off window (`off_start` to `off_end`) and day/dim brightness levels, reconciles on device reconnects or Home Assistant restarts/reloads after a configurable `boot_settle` delay, enforces an optional firmware night mode `select` entity to `Off`, corrects manual changes after `manual_grace`, verifies and retries writes that did not take, and enforces override, blocker, and extra-condition controls.
