# CHANGELOG — WITB Transit Room Driver

## 1.0.2 — 2026-12-29 — Remove no-op `max_exceeded` (#144)

- Remove no-op `max_exceeded: silent`; it is ignored with `mode: restart`. No behaviour change.

## 1.0.1 — 2026-12-10 — Minimum Home Assistant 2026.12.1 (#56)

- Minimum Home Assistant version raised to 2026.12.1 (`min_version`). No behaviour change.

## Unreleased

- source_url fixed (metadata only; no behaviour or version change).

## v1.0.0

Initial release.

- PIR-only occupancy driver for transit areas (hallways, stairs, open connectors).
- Hold-timer decay model: motion ON restarts the hold timer; occupancy clears when the timer expires.
- Outputs `occupied_effective` as an `input_boolean` compatible with WITB+ Actions v2.
- Case-statement priority pattern with sequential `choose` blocks:
  - Motion ON — assert occupied, restart decay timer.
  - Hold timer finished — clear occupancy.
  - Keepalive ON — extend hold without re-triggering the timer.
  - Instant OFF — force occupancy off immediately and cancel timer.
  - Suppress timer — rearm mitigation for PIR dead-time.
  - Maintenance override — hold occupancy on indefinitely.
  - HA restart — restore state if motion is currently on.
- Day/night hold durations configurable via sun entity or boolean helper.
- Minimum ON seconds guard to prevent flicker on brief transits.
