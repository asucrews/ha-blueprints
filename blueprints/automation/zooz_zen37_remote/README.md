# zooz_zen37_remote/

Z-Wave JS Central Scene automation blueprint for the Zooz ZEN37 800LR 4-button wall remote.

## Current version

**v1 (`1.0.0`)** — see [`v1/README_zooz_zen37_remote_v1.md`](v1/README_zooz_zen37_remote_v1.md)

## Summary

Maps Z-Wave JS Central Scene events (`zwave_js_value_notification`, `command_class: 91`) from a Zooz ZEN37 800LR 4-button wall remote (`001`–`004` = Buttons 1–4; `1x`–`5x` tap, `held`, and `released`) to configurable action sequences, with queued execution (`mode: queued`, `max: 10`, `max_exceeded: silent`) and optional override, blocking-entity, and extra-condition gating. No helper entities or packages are required.
