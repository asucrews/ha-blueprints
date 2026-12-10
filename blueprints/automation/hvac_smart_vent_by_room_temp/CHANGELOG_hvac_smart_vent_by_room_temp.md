# CHANGELOG — HVAC Smart Vent by Room Temperature

All notable changes to `hvac_smart_vent_by_room_temp.yaml` are documented here.
Versioning follows [Semantic Versioning](https://semver.org/).

---

## [1.0.1] — 2026-12-10 — Minimum Home Assistant 2026.12.1 (#56)

- Minimum Home Assistant version raised to 2026.12.1 (`min_version`). No behaviour change.

---

## [1.0.0] — Initial recorded release

- Recorded version `1.0.0` in blueprint `name` and description `Version:` header (metadata only, no behaviour change (#14)).
- Controls a room smart vent (`cover.set_cover_tilt_position`) from thermostat `hvac_action` (`cooling`, `heating`, `idle`) and a room temperature sensor.
