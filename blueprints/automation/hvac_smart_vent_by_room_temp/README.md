# README — hvac_smart_vent_by_room_temp

**Blueprint:** `hvac_smart_vent_by_room_temp.yaml`
**Version:** 1.0.0 (see `CHANGELOG_hvac_smart_vent_by_room_temp.md`)
**Domain:** automation
**Path:** `blueprints/automation/hvac_smart_vent_by_room_temp/hvac_smart_vent_by_room_temp.yaml`
**Min HA version:** not declared

> **Folder layout note:** This blueprint intentionally lives directly under `hvac_smart_vent_by_room_temp/` without a `v1/` subfolder. It is kept at its original path so existing `source_url` and Home Assistant blueprint import URLs do not break.

---

## Overview

Controls a room smart vent (`cover.set_cover_tilt_position`: `100` = open, `0` = closed) using the thermostat's `hvac_action` attribute (`cooling`, `heating`, `idle`) and a room temperature sensor. Designed for thermostats in Auto mode that switch between heating, cooling, and idle.

---

## How It Works

- **Triggers:** `hvac_action` attribute changes on `climate_entity`, state changes on `room_temperature_sensor`, and `homeassistant` `start`.
- **Condition:** Skips execution when `room_temperature_sensor` is `unknown`, `unavailable`, `none`, or empty.
- **Cooling (`hvac_action == 'cooling'`):** Opens vent (`tilt_position: 100`) at or above `cooling_open_temp` when not fully open; closes vent (`tilt_position: 0`) at or below `cooling_close_temp` when open.
- **Heating (`hvac_action == 'heating'`):** Opens vent (`tilt_position: 100`) at or below `heating_open_temp` when not fully open; closes vent (`tilt_position: 0`) at or above `heating_close_temp` when open.
- **Idle:** Does nothing; vent remains in its current position.

---

## Related Docs

- `docs/blueprints/hvac_smart_vent_by_room_temp.md`
