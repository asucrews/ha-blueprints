# CHANGELOG — Proximity Test

All notable changes to `proximity_test.yaml` are documented here.
Versioning follows [Semantic Versioning](https://semver.org/).

---

## [1.1.0] — 2026-12-15 — Narrow proximity_entity selector to sensor domain (#77)

- Narrowed the `proximity_entity` input selector from `[proximity, sensor]` to `sensor` only; legacy `proximity`-domain entities no longer exist in Home Assistant.

---

## [1.0.3] — 2026-12-14 — Drop obsolete proximity-entity distance fallback (#75)

- Removed the `state_attr(proximity_entity, 'distance')` fallback from `current_distance` and both template triggers (`approaching`, `departing`), reading `states(proximity_entity) | float(-1)` directly. Behaviour for sensor-domain distance entities is unchanged (`-1` still represents `unknown`/`unavailable`).
- Updated blueprint and `proximity_entity` input descriptions to note that a distance sensor is required because legacy `proximity`-domain entities no longer exist in Home Assistant.

---

## [1.0.2] — 2026-12-10 — Minimum Home Assistant 2026.12.1 (#56)

- Minimum Home Assistant version raised to 2026.12.1 (`min_version`). No behaviour change.

---

## [1.0.1]

- Personal example IDs in the input descriptions replaced with placeholders (#11). No behaviour change.

---

## [1.0.0] — Initial recorded release

- Recorded version `1.0.0` in blueprint `name` and description `Version:` header (metadata only, no behaviour change (#14)).
- Sends Companion app notifications on proximity threshold approach and departure for testing proximity trigger reliability without touching a garage door or Car Tag gate.
