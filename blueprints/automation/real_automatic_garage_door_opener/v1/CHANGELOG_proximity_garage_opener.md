# CHANGELOG — Proximity Garage Opener

All notable changes to `proximity_garage_opener.yaml` are documented here.
Versioning follows [Semantic Versioning](https://semver.org/).

---

## [1.0.2] — 2026-12-10 — Minimum Home Assistant 2026.12.1 (#56)

- Minimum Home Assistant version raised to 2026.12.1 (`min_version`). No behaviour change.

---

## [1.0.1]

- Personal example IDs in the input descriptions replaced with placeholders (#11). No behaviour change.

---

## [1.0.0] — Initial recorded release

- Recorded version `1.0.0` in blueprint `name` and description `Version:` header (metadata only, no behaviour change (#14)).
- Opens the garage door when a tracked person approaches within `distance_threshold`, confirmed by a Car Tag iBeacon sensor, with a one-shot arrival latch, cooldown, and notification.
