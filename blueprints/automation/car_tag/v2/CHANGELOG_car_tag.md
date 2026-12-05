# Changelog

## 2.0.0

- BLE and Node Status both open a closed cover, with zero debounce by default.
- Ignore unknown startup transitions; gate unavailable reconnects on HA uptime.
- Optional parked/out helper based on last garage RSSI at tag loss.
- Remove close timer, person and template door-status dependencies.
