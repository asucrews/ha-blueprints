# README — real_automatic_garage_door_opener v1

**Blueprints:** `proximity_garage_opener.yaml` (`1.0.2`), `proximity_test.yaml` (`1.0.3`)
**Domain:** automation
**Min HA version:** 2026.12.1

---

## Overview

This folder contains two blueprints for proximity-based garage arrival automation:

1. **`proximity_garage_opener.yaml`** — Opens the garage door when a tracked person approaches within `distance_threshold`, confirmed by a Car Tag iBeacon `binary_sensor`, an off-home `person`/`device_tracker` check, a closed door check, and a one-shot arrival latch (`input_boolean`) plus cooldown delay.
2. **`proximity_test.yaml`** — Notification-only test blueprint for validating proximity `approaching` and `departing` trigger reliability before connecting a garage door or Car Tag gate.

`proximity_test.yaml` requires a `sensor` domain distance entity (reading its state; legacy `proximity`-domain entities no longer exist in Home Assistant). `proximity_garage_opener.yaml` still accepts either `proximity` domain entities (reading the `distance` attribute) or `sensor` domain distance entities.

---

## Files

| File | Purpose |
|---|---|
| `proximity_garage_opener.yaml` | Production arrival garage opener blueprint |
| `proximity_test.yaml` | Notification-only proximity trigger test blueprint |
| `proximity_garage_opener_helpers.yaml` | Companion `input_boolean` arrival latch package template |
| `CHANGELOG_proximity_garage_opener.md` | Version history for `proximity_garage_opener.yaml` |
| `CHANGELOG_proximity_test.md` | Version history for `proximity_test.yaml` |

---

## Related Docs

- `docs/blueprints/real_automatic_garage_door_opener.md`
