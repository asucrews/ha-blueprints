# Changelog

## 2.1.1 — 2026-12-10 — Minimum Home Assistant 2026.12.1 (#56)

- Minimum Home Assistant version raised to 2026.12.1 (`min_version`). No behaviour change.

## 2.1.0

- New `min_off_time` (default 60 s): ignore appearances after a short off or
  unavailable period (radio flaps, Wi-Fi reconnects, HA restarts).
- New `rssi_max_age` (default 60 s): ignore stale garage RSSI at tag loss.
- Node Status loss also triggers on `unavailable`, which is how the ESPHome
  integration reports a disconnected device.

## 2.0.0

- BLE and Node Status both open a closed cover, with zero debounce by default.
- Ignore unknown startup transitions; gate unavailable reconnects on HA uptime.
- Optional parked/out helper based on last garage RSSI at tag loss.
- Remove close timer, person and template door-status dependencies.
