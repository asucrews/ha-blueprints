# away_arm_check/

Leave and arm with checks script blueprint.

## Current version

**v1 (`1.0.0`)** — see [`v1/README_away_arm_check_v1.md`](v1/README_away_arm_check_v1.md)

## Summary

Runs optional pre-arm scripts sequentially (awaiting each), commands configured locks to lock and covers to close, waits up to `check_timeout` for every lock to report `locked` and every cover to report `closed`, then arms an `alarm_control_panel` in the selected mode—or sends a detailed failure notification without arming if any lock or cover is not secured.
